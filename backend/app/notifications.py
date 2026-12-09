"""Notification service: tells the owner on their phone that their item was found.

Channels (all optional except the in-app inbox, which always works):
  1. In-app inbox        -- always stored, polled by the frontend. This is the
                            channel judges see working live during a demo.
  2. Web Push            -- real push to phone/desktop browsers via the Web Push
                            protocol (VAPID). Works on Android Chrome and,
                            for installed PWAs, iOS Safari 16.4+. No API key
                            needed by the user; the server generates/uses a
                            VAPID keypair (set VAPID_PUBLIC_KEY /
                            VAPID_PRIVATE_KEY in production, see .env.example).
  3. Firebase Cloud      -- real push to Android/iOS apps. Enabled automatically
     Messaging (FCM)        when firebase-admin is installed AND a service-account
                            credential is configured (GOOGLE_APPLICATION_CREDENTIALS
                            or FIREBASE_SERVICE_ACCOUNT_JSON). This is the
                            "Google Services" push path for native apps.
  4. Email (SMTP)        -- sent when SMTP_HOST is configured and the item
                            report includes an email address.
  5. Webhook             -- POSTs the event JSON to NOTIFICATION_WEBHOOK_URL,
                            e.g. a Twilio/WhatsApp/SMS bridge function.

If no mobile channel is configured yet, notifications are still recorded in
the inbox and their channel attempt is logged as "queued", so the workflow
never breaks. See NOTIFICATIONS.md for the full setup guide.
"""
import base64
import json
import logging
import os
import smtplib
import uuid
from email.message import EmailMessage
from typing import Any, Dict, List, Optional

logger = logging.getLogger("notifications")

# --------------------------------------------------------------------------
# In-memory stores (same pattern as ITEMS / NEGOTIATIONS in main.py).
# Swap for a database + Redis pub/sub in production.
# --------------------------------------------------------------------------
NOTIFICATIONS: List[Dict[str, Any]] = []
PUSH_SUBSCRIPTIONS: Dict[str, Dict[str, Any]] = {}   # endpoint -> {name, subscription}
DEVICE_TOKENS: Dict[str, Dict[str, Any]] = {}        # fcm token -> {name, platform}

# --------------------------------------------------------------------------
# VAPID keys for Web Push
# --------------------------------------------------------------------------
def _b64url_nopad(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _load_or_generate_vapid():
    """Return (public_key_b64url, private_key_pem). Generates an ephemeral
    keypair when env vars are absent so local/dev push works out of the box.
    NOTE: ephemeral keys change on every restart, which invalidates existing
    subscriptions -- set the env vars in production (see .env.example)."""
    pub_env = os.getenv("VAPID_PUBLIC_KEY", "").strip()
    priv_env = os.getenv("VAPID_PRIVATE_KEY", "").strip().replace("\\n", "\n")
    if pub_env and priv_env:
        return pub_env, priv_env
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec

        key = ec.generate_private_key(ec.SECP256R1())
        nums = key.public_key().public_numbers()
        uncompressed = b"\x04" + nums.x.to_bytes(32, "big") + nums.y.to_bytes(32, "big")
        pem = key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("ascii")
        if not (pub_env and priv_env):
            logger.warning(
                "VAPID_PUBLIC_KEY/VAPID_PRIVATE_KEY not set -- generated an ephemeral "
                "keypair for this process. Set them in .env for stable subscriptions."
            )
        return pub_env or _b64url_nopad(uncompressed), priv_env or pem
    except Exception as exc:  # cryptography missing etc. -- push simply disabled
        logger.warning("Could not initialise VAPID keys: %s", exc)
        return pub_env, priv_env


VAPID_PUBLIC_KEY, _VAPID_PRIVATE_KEY = _load_or_generate_vapid()
VAPID_SUBJECT = os.getenv("VAPID_SUBJECT", "mailto:lostfound@example.com")

# --------------------------------------------------------------------------
# Firebase Cloud Messaging (optional, lazily initialised)
# --------------------------------------------------------------------------
_fcm_app = None


def _get_fcm_app():
    global _fcm_app
    if _fcm_app is not None:
        return _fcm_app
    cred_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "")
    cred_json = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "")
    if not cred_path and not cred_json:
        return None
    try:
        import firebase_admin
        from firebase_admin import credentials

        if cred_json:
            cred = credentials.Certificate(json.loads(cred_json))
        else:
            cred = credentials.Certificate(cred_path)
        _fcm_app = firebase_admin.initialize_app(cred)
        logger.info("Firebase Cloud Messaging initialised for app push.")
        return _fcm_app
    except Exception as exc:
        logger.warning("FCM disabled (could not initialised Firebase Admin): %s", exc)
        return None


def fcm_enabled() -> bool:
    return _get_fcm_app() is not None


def webhook_enabled() -> bool:
    return bool(os.getenv("NOTIFICATION_WEBHOOK_URL", "").strip())


def email_enabled() -> bool:
    return bool(os.getenv("SMTP_HOST", "").strip())


def push_config() -> Dict[str, Any]:
    return {
        "web_push_enabled": bool(_VAPID_PRIVATE_KEY),
        "vapid_public_key": VAPID_PUBLIC_KEY,
        "fcm_enabled": fcm_enabled(),
        "email_enabled": email_enabled(),
        "webhook_enabled": webhook_enabled(),
    }


# --------------------------------------------------------------------------
# Channel senders -- each returns (status, detail) and never raises.
# --------------------------------------------------------------------------
def _norm(name: Optional[str]) -> str:
    return (name or "").strip().lower()


def _targets(recipient_name: str, registry: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Subscriptions/devices belonging to this recipient.
    Registrations without a name are treated as this-device demo targets.
    NOTE: in production, recipient identity comes from auth, not a typed name."""
    r = _norm(recipient_name)
    matched = [v for v in registry.values() if _norm(v.get("name")) == r and r]
    if matched:
        return matched
    return [v for v in registry.values() if not _norm(v.get("name"))]


def _send_web_push(recipient_name: str, title: str, body: str, data: Dict[str, Any]) -> Dict[str, Any]:
    if not _VAPID_PRIVATE_KEY:
        return {"channel": "web_push", "status": "disabled", "detail": "VAPID keys not configured"}
    targets = _targets(recipient_name, PUSH_SUBSCRIPTIONS)
    if not targets:
        return {"channel": "web_push", "status": "queued", "detail": "No subscribed device yet -- tap 'Enable mobile notifications' on the phone"}
    try:
        from pywebpush import WebPushException, webpush

        payload = json.dumps({"title": title, "body": body, "url": "/", "data": data})
        sent = 0
        for t in targets:
            try:
                webpush(
                    subscription_info=t["subscription"],
                    data=payload,
                    vapid_private_key=_VAPID_PRIVATE_KEY,
                    vapid_claims={"sub": VAPID_SUBJECT},
                    timeout=10,
                )
                sent += 1
            except WebPushException as exc:
                logger.warning("Web Push failed for %s: %s", t.get("name"), exc)
        return {"channel": "web_push", "status": "delivered" if sent else "failed", "detail": f"Sent to {sent}/{len(targets)} device(s)"}
    except Exception as exc:
        return {"channel": "web_push", "status": "failed", "detail": str(exc)[:200]}


def _send_fcm(recipient_name: str, title: str, body: str, data: Dict[str, Any]) -> Dict[str, Any]:
    targets = _targets(recipient_name, DEVICE_TOKENS)
    if not targets:
        return {"channel": "fcm", "status": "queued", "detail": "No registered app device token yet"}
    app_handle = _get_fcm_app()
    if app_handle is None:
        return {"channel": "fcm", "status": "queued", "detail": f"{len(targets)} device token(s) registered; set Firebase credentials to deliver"}
    try:
        from firebase_admin import messaging

        safe_data = {k: str(v) for k, v in data.items()}
        sent = 0
        for t in targets:
            try:
                messaging.send(
                    messaging.Message(
                        notification=messaging.Notification(title=title, body=body),
                        data=safe_data,
                        token=t["token"],
                    )
                )
                sent += 1
            except Exception as exc:
                logger.warning("FCM send failed: %s", exc)
        return {"channel": "fcm", "status": "delivered" if sent else "failed", "detail": f"Sent to {sent}/{len(targets)} device(s)"}
    except Exception as exc:
        return {"channel": "fcm", "status": "failed", "detail": str(exc)[:200]}


def _send_email(address: str, title: str, body: str) -> Dict[str, Any]:
    if not email_enabled():
        return {"channel": "email", "status": "disabled", "detail": "SMTP_HOST not configured"}
    if not address:
        return {"channel": "email", "status": "skipped", "detail": "No email on the item report"}
    try:
        msg = EmailMessage()
        msg["Subject"] = title
        msg["From"] = os.getenv("SMTP_FROM", "lostfound@example.com")
        msg["To"] = address
        msg.set_content(body)
        host = os.environ["SMTP_HOST"]
        port = int(os.getenv("SMTP_PORT", "587"))
        user = os.getenv("SMTP_USER", "")
        password = os.getenv("SMTP_PASSWORD", "")
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.starttls()
            if user:
                server.login(user, password)
            server.send_message(msg)
        return {"channel": "email", "status": "delivered", "detail": f"Emailed {address}"}
    except Exception as exc:
        return {"channel": "email", "status": "failed", "detail": str(exc)[:200]}


def _send_webhook(event: Dict[str, Any]) -> Dict[str, Any]:
    url = os.getenv("NOTIFICATION_WEBHOOK_URL", "").strip()
    if not url:
        return {"channel": "webhook", "status": "disabled", "detail": "NOTIFICATION_WEBHOOK_URL not set"}
    try:
        import httpx

        r = httpx.post(url, json=event, timeout=10)
        return {"channel": "webhook", "status": "delivered" if r.status_code < 300 else "failed", "detail": f"HTTP {r.status_code}"}
    except Exception as exc:
        return {"channel": "webhook", "status": "failed", "detail": str(exc)[:200]}


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------
def notify(
    recipient_name: str,
    event_type: str,
    title: str,
    body: str,
    *,
    email: str = "",
    context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Record a notification in the inbox and fan out to every mobile channel.
    Never includes verification secrets -- only safe, public item info."""
    from backend.app.agents import now  # local import: agents is imported by main first

    data = dict(context or {})
    record: Dict[str, Any] = {
        "id": str(uuid.uuid4()),
        "recipient_name": recipient_name or "Owner",
        "type": event_type,
        "title": title,
        "body": body,
        "context": data,
        "read": False,
        "created_at": now(),
    }
    attempts = [
        {"channel": "inbox", "status": "delivered", "detail": "Stored in notification inbox"},
        _send_web_push(recipient_name, title, body, data),
        _send_fcm(recipient_name, title, body, data),
        _send_email(email, title, body),
        _send_webhook(record),
    ]
    record["delivery"] = attempts
    NOTIFICATIONS.insert(0, record)
    logger.info("Notification [%s] -> %s: %s", event_type, recipient_name, title)
    return record


def notify_once(dedupe_key: str, *args, **kwargs) -> Optional[Dict[str, Any]]:
    """Send only the first time per dedupe key (e.g. re-clicking Match in the
    UI must not spam the owner's phone). Returns None if already sent."""
    for existing in NOTIFICATIONS:
        if existing.get("context", {}).get("dedupe_key") == dedupe_key:
            return None
    ctx = dict(kwargs.get("context") or {})
    ctx["dedupe_key"] = dedupe_key
    kwargs["context"] = ctx
    return notify(*args, **kwargs)
