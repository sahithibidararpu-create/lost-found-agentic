from pathlib import Path
from uuid import uuid4
from typing import Optional, Dict, Any

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from backend.app.agents import (
    MatcherAgent, VerificationAgent, CustodyAgent, LogisticsAgent, Orchestrator, now
)
from backend.app.ai_engine import is_google_ai_enabled
from backend.app import notifications as notif

app = FastAPI(title="Lost & Found Detective", version="2.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

ITEMS: Dict[str, Dict[str, Any]] = {}
NEGOTIATIONS: Dict[str, Dict[str, Any]] = {}
SECRET_FIELDS = {"serial_last4", "distinguishing_features", "location_detail"}

def sanitize(item: Dict[str, Any]) -> Dict[str, Any]:
    clean = dict(item)
    for f in SECRET_FIELDS:
        if f in clean:
            clean[f] = "[HIDDEN FOR VERIFICATION SECURITY]"
    return clean

class ItemIn(BaseModel):
    type: str
    title: str
    description: str
    category: str = "other"
    color: Optional[str] = ""
    brand: Optional[str] = ""
    location: Optional[str] = ""
    terminal: Optional[str] = ""
    gate: Optional[str] = ""
    reported_by: Optional[str] = ""
    reporter_phone: Optional[str] = ""   # mobile number for SMS/WhatsApp bridge
    reporter_email: Optional[str] = ""   # email fallback for notifications
    serial_last4: Optional[str] = ""
    distinguishing_features: Optional[str] = ""
    location_detail: Optional[str] = ""
    image_url: Optional[str] = ""

class VerifyIn(BaseModel):
    answers: Dict[str, str]

class PushSubscribeIn(BaseModel):
    name: str = ""
    subscription: Dict[str, Any]

class DeviceTokenIn(BaseModel):
    name: str = ""
    token: str
    platform: str = "android"   # android | ios | web

class NotificationCreateIn(BaseModel):
    recipient_name: str
    title: str
    body: str
    type: str = "custom"

class NegotiationIn(BaseModel):
    lost_item_id: str
    found_item_id: str
    owner_name: str = "Owner"
    delivery_preference: str = "pickup"

@app.get("/health")
def health():
    return {"ok": True, "items": len(ITEMS), "negotiations": len(NEGOTIATIONS), "google_ai_enabled": is_google_ai_enabled(), "notifications": len(notif.NOTIFICATIONS), "push": notif.push_config()}

@app.get("/api/agents")
def agents():
    return {"agents": [
        {"name": "MatcherAgent", "role": "Matches lost reports against found items"},
        {"name": "VerificationAgent", "role": "Verifies ownership with private-detail questions"},
        {"name": "CustodyAgent", "role": "Creates finder -> staff -> owner chain of custody"},
        {"name": "LogisticsAgent", "role": "Pickup / locker / courier / flight-tag options"},
        {"name": "NegotiationOrchestrator", "role": "Runs the whole agentic workflow"},
        {"name": "NotificationAgent", "role": "Sends 'your item was found' alerts to the owner's phone (Web Push / Firebase FCM / Email)"},
    ]}

@app.post("/api/items", status_code=status.HTTP_201_CREATED)
def create_item(item: ItemIn):
    data = item.model_dump()
    data["id"] = str(uuid4())
    data["created_at"] = now()
    ITEMS[data["id"]] = data
    return sanitize(data)

@app.get("/api/items")
def list_items(type: Optional[str] = None):
    res = list(ITEMS.values())
    if type:
        res = [i for i in res if i["type"] == type]
    return {"items": [sanitize(i) for i in res], "count": len(res)}

@app.get("/api/items/{item_id}")
def get_item(item_id: str):
    if item_id not in ITEMS:
        raise HTTPException(404, "Item not found")
    return sanitize(ITEMS[item_id])

@app.post("/api/agent/match/{lost_item_id}")
def run_matcher(lost_item_id: str):
    lost = ITEMS.get(lost_item_id)
    if not lost:
        raise HTTPException(404, "Lost item not found")
    matches, steps = MatcherAgent().match(lost, list(ITEMS.values()))
    for m in matches:
        f = ITEMS.get(m["found_item_id"], {})
        m["found_title"] = f.get("title"); m["found_location"] = f.get("location")
    # Notify the owner on their phone/push device: their item was found.
    if matches:
        best = matches[0]
        notifications_sent = []
        for m in matches:
            if m["score"] < 50:
                continue
            f = ITEMS.get(m["found_item_id"], {})
            rec = notif.notify_once(
                f"match:{lost_item_id}:{m['found_item_id']}",
                lost.get("reported_by") or "Owner",
                "item_found",
                "🧳 Your item was found!",
                f"Good news! Your '{lost.get('title')}' was found at {f.get('location') or 'the airport'} "
                f"({m['score']}% match). Open Lost & Found Detective to verify ownership and collect it.",
                email=lost.get("reporter_email") or "",
                context={
                    "lost_item_id": lost_item_id,
                    "found_item_id": m["found_item_id"],
                    "match_score": m["score"],
                    "item_title": lost.get("title"),
                    "location": f.get("location"),
                    "phone": lost.get("reporter_phone"),
                },
            )
            if rec:
                notifications_sent.append(rec["id"])
        steps.append({
            "agent": "NotificationAgent",
            "action": f"Owner notified on mobile/inbox: 'Your item was found' ({len(notifications_sent)} alert(s) sent)",
            "at": now(),
        })
    return {"lost_item_id": lost_item_id, "matches": matches, "agent_steps": steps, "google_ai_active": is_google_ai_enabled()}

@app.post("/api/negotiations", status_code=status.HTTP_201_CREATED)
def create_negotiation(body: NegotiationIn):
    lost = ITEMS.get(body.lost_item_id); found = ITEMS.get(body.found_item_id)
    if not lost or not found:
        raise HTTPException(404, "Lost or found item not found")
    neg = Orchestrator().create(lost, found, body.owner_name, body.delivery_preference)
    NEGOTIATIONS[neg["id"]] = neg
    return neg

@app.get("/api/negotiations/{neg_id}")
def get_negotiation(neg_id: str):
    neg = NEGOTIATIONS.get(neg_id)
    if not neg:
        raise HTTPException(404, "Negotiation not found")
    return neg

@app.post("/api/negotiations/{neg_id}/verify")
def verify_owner(neg_id: str, body: VerifyIn):
    neg = NEGOTIATIONS.get(neg_id)
    if not neg:
        raise HTTPException(404, "Negotiation not found")
    found = ITEMS.get(neg["found_item_id"])
    if not found:
        raise HTTPException(404, "Found item missing")
    passed, score, step = VerificationAgent().verify(found, body.answers)
    neg["steps"].append(step)
    neg["verification_score"] = score
    if passed:
        chain, cstep = CustodyAgent().build(found, neg["owner_name"])
        neg["custody_chain"] = chain
        neg["steps"].append(cstep)
        neg["status"] = "VERIFIED - READY FOR HANDOFF"
        # Tell the owner on their phone: verified and ready for handoff.
        lost = ITEMS.get(neg["lost_item_id"], {})
        notif.notify_once(
            f"verified:{neg['id']}",
            neg.get("owner_name") or lost.get("reported_by") or "Owner",
            "item_verified",
            "✅ Ownership verified — ready for handoff!",
            f"Your '{found.get('title')}' has been verified ({score}%). "
            f"Recovery option: {(neg.get('selected_logistics') or {}).get('name', 'Pickup')}. "
            f"Please collect it from Lost & Found or tap the app for next steps.",
            email=lost.get("reporter_email") or "",
            context={
                "negotiation_id": neg["id"],
                "found_item_id": found.get("id"),
                "item_title": found.get("title"),
                "verification_score": score,
                "phone": lost.get("reporter_phone"),
            },
        )
    else:
        neg["status"] = "VERIFICATION_FAILED - try again"
    return neg

# --------------------------------------------------------------------------
# Notifications: inbox + mobile push registration
# --------------------------------------------------------------------------

@app.get("/api/notifications/push-config")
def push_config():
    return notif.push_config()


@app.post("/api/notifications/subscribe", status_code=status.HTTP_201_CREATED)
def subscribe_push(body: PushSubscribeIn):
    sub = body.subscription or {}
    endpoint = sub.get("endpoint", "")
    if not endpoint or "keys" not in sub:
        raise HTTPException(400, "Invalid push subscription")
    notif.PUSH_SUBSCRIPTIONS[endpoint] = {"name": body.name or "", "subscription": sub}
    return {"ok": True, "endpoint": endpoint[:60] + "..."}


@app.delete("/api/notifications/subscribe")
def unsubscribe_push(endpoint: str):
    notif.PUSH_SUBSCRIPTIONS.pop(endpoint, None)
    return {"ok": True}


@app.post("/api/notifications/device-token", status_code=status.HTTP_201_CREATED)
def register_device_token(body: DeviceTokenIn):
    if not body.token.strip():
        raise HTTPException(400, "Empty device token")
    notif.DEVICE_TOKENS[body.token.strip()] = {"name": body.name or "", "token": body.token.strip(), "platform": body.platform}
    return {"ok": True, "platform": body.platform}


@app.get("/api/notifications")
def list_notifications(recipient: Optional[str] = None, unread_only: bool = False):
    res = list(notif.NOTIFICATIONS)
    if recipient:
        r = recipient.strip().lower()
        res = [n for n in res if n["recipient_name"].strip().lower() == r or not n["recipient_name"].strip()]
    if unread_only:
        res = [n for n in res if not n["read"]]
    return {"notifications": res, "count": len(res), "unread": sum(1 for n in notif.NOTIFICATIONS if not n["read"])}


@app.post("/api/notifications/{notification_id}/read")
def mark_read(notification_id: str):
    for n in notif.NOTIFICATIONS:
        if n["id"] == notification_id:
            n["read"] = True
            return n
    raise HTTPException(404, "Notification not found")


@app.post("/api/notifications", status_code=status.HTTP_201_CREATED)
def create_notification(body: NotificationCreateIn):
    return notif.notify(body.recipient_name, body.type, body.title, body.body)

FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "index.html"

@app.get("/sw.js", include_in_schema=False)
def service_worker():
    sw = FRONTEND.parent / "sw.js"
    if sw.exists():
        return FileResponse(sw, media_type="application/javascript")
    raise HTTPException(404, "Service worker not found")


@app.get("/", include_in_schema=False)
def home():
    if FRONTEND.exists():
        return FileResponse(FRONTEND)
    return JSONResponse({"message": "Lost & Found API active. Frontend index.html not found."})
