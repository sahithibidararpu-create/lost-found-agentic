"""Integration tests for the Lost & Found agentic system.

Covers: item CRUD, secret hiding (security), matcher scoring,
negotiation creation, ownership verification pass/fail,
Google AI flag, and 404 error handling.
"""
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))

os.environ["GEMINI_API_KEY"] = ""
os.environ["GOOGLE_API_KEY"] = ""

from fastapi.testclient import TestClient

from backend.app.main import app


def make_item(client, **overrides):
    payload = {
        "type": "found",
        "title": "Black Sony Headphones",
        "description": "Black Sony headphones lost near gate seating area",
        "category": "electronics",
        "color": "black",
        "brand": "Sony",
        "location": "Terminal 2 Gate 14 seating",
        "terminal": "T2",
        "gate": "14",
        "reported_by": "Priya (Finder)",
        "serial_last4": "4821",
        "distinguishing_features": "red sticker on right earcup",
        "location_detail": "left window seat near charging point",
        "image_url": "http://example.com/photo.jpg",
    }
    payload.update(overrides)
    r = client.post("/api/items", json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def make_pair(client):
    """Create one found item (with secrets) and one matching lost item."""
    found = make_item(client, type="found")
    lost = make_item(client, type="lost", title="Sony Headphones",
                     description="Black Sony headphones lost near gate seating",
                     serial_last4="", distinguishing_features="", location_detail="",
                     reported_by="Arjun (Owner)")
    return lost, found


# ---------- Items ----------

def test_create_item_returns_id_and_title():
    client = TestClient(app)
    data = make_item(client, title="Test Item")
    assert "id" in data
    assert data["title"] == "Test Item"


def test_public_listing_hides_secrets():
    client = TestClient(app)
    make_item(client)
    r = client.get("/api/items")
    assert r.status_code == 200
    item = r.json()["items"][0]
    assert item["serial_last4"] == "[HIDDEN FOR VERIFICATION SECURITY]"
    assert item["distinguishing_features"] == "[HIDDEN FOR VERIFICATION SECURITY]"
    assert item["location_detail"] == "[HIDDEN FOR VERIFICATION SECURITY]"


def test_get_item_by_id():
    client = TestClient(app)
    created = make_item(client, title="FindMe")
    r = client.get(f"/api/items/{created['id']}")
    assert r.status_code == 200
    assert r.json()["title"] == "FindMe"


def test_missing_item_returns_404():
    client = TestClient(app)
    assert client.get("/api/items/does-not-exist").status_code == 404


# ---------- Matcher agent ----------

def test_matcher_returns_scores():
    client = TestClient(app)
    lost, found = make_pair(client)
    r = client.post(f"/api/agent/match/{lost['id']}")
    assert r.status_code == 200, r.text
    data = r.json()
    assert len(data["matches"]) >= 1
    assert data["matches"][0]["found_item_id"] == found["id"]
    assert data["matches"][0]["score"] >= 25
    assert data["google_ai_active"] is False


def test_matcher_missing_item_404():
    client = TestClient(app)
    assert client.post("/api/agent/match/nope").status_code == 404


# ---------- Negotiation + verification ----------

def test_negotiation_creation():
    client = TestClient(app)
    lost, found = make_pair(client)
    r = client.post("/api/negotiations", json={
        "lost_item_id": lost["id"],
        "found_item_id": found["id"],
        "owner_name": "Arjun (Owner)",
        "delivery_preference": "pickup",
    })
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["status"] == "AWAITING_VERIFICATION"
    assert data["verification_questions"]
    assert data["logistics_options"]
    neg_id = data["id"]

    r2 = client.get(f"/api/negotiations/{neg_id}")
    assert r2.status_code == 200
    assert r2.json()["id"] == neg_id


def test_missing_negotiation_404():
    client = TestClient(app)
    assert client.get("/api/negotiations/nope").status_code == 404
    r = client.post("/api/negotiations", json={
        "lost_item_id": "x", "found_item_id": "y",
        "owner_name": "A", "delivery_preference": "pickup",
    })
    assert r.status_code == 404


def test_verification_pass_with_correct_secrets():
    client = TestClient(app)
    lost, found = make_pair(client)
    neg = client.post("/api/negotiations", json={
        "lost_item_id": lost["id"], "found_item_id": found["id"],
        "owner_name": "Arjun", "delivery_preference": "courier",
    }).json()

    r = client.post(f"/api/negotiations/{neg['id']}/verify", json={"answers": {
        "serial_last4": "4821",
        "distinguishing_features": "red sticker",
        "color": "black",
    }})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["verification_score"] >= 50
    assert "VERIFIED" in data["status"]
    assert data["custody_chain"]


def test_verification_fail_with_wrong_secrets():
    client = TestClient(app)
    lost, found = make_pair(client)
    neg = client.post("/api/negotiations", json={
        "lost_item_id": lost["id"], "found_item_id": found["id"],
        "owner_name": "Stranger", "delivery_preference": "pickup",
    }).json()

    r = client.post(f"/api/negotiations/{neg['id']}/verify", json={"answers": {
        "serial_last4": "0000",
        "distinguishing_features": "blue paint",
        "color": "white",
        "location_detail": "somewhere else entirely",
    }})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["verification_score"] < 50
    assert "FAILED" in data["status"]


# ---------- System / Google services ----------

def test_health_and_google_ai_flag():
    client = TestClient(app)
    r = client.get("/health")
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert "google_ai_enabled" in data


def test_agent_list_endpoint():
    client = TestClient(app)
    r = client.get("/api/agents")
    assert r.status_code == 200
    names = [a["name"] for a in r.json()["agents"]]
    assert "MatcherAgent" in names
    assert "VerificationAgent" in names
    assert "NegotiationOrchestrator" in names
    assert "NotificationAgent" in names


# ---------- Notifications (mobile "your item was found") ----------

def test_matcher_sends_found_notification():
    client = TestClient(app)
    lost, found = make_pair(client)
    # Match (>=50% here) must alert the owner: "Your item was found"
    r = client.post(f"/api/agent/match/{lost['id']}")
    assert r.status_code == 200, r.text

    nr = client.get("/api/notifications", params={"recipient": "Arjun (Owner)"})
    assert nr.status_code == 200
    notifs = nr.json()["notifications"]
    assert len(notifs) == 1
    n = notifs[0]
    assert "found" in n["title"].lower()
    assert n["type"] == "item_found"
    channels = {d["channel"]: d["status"] for d in n["delivery"]}
    assert channels["inbox"] == "delivered"
    assert channels["web_push"] in ("queued", "disabled", "delivered", "failed")
    # Secrets must never appear in a notification
    assert "4821" not in n["body"] and "red sticker" not in n["body"]

    # Re-clicking Match must not spam the owner's phone (dedupe)
    client.post(f"/api/agent/match/{lost['id']}")
    nr2 = client.get("/api/notifications", params={"recipient": "Arjun (Owner)"})
    assert len(nr2.json()["notifications"]) == 1


def test_push_subscription_and_device_token():
    client = TestClient(app)
    r = client.post("/api/notifications/subscribe", json={
        "name": "Arjun (Owner)",
        "subscription": {
            "endpoint": "https://fcm.googleapis.com/fcm/send/fake-endpoint",
            "keys": {"auth": "fake-auth", "p256dh": "fake-p256dh"},
        },
    })
    assert r.status_code == 201, r.text
    assert r.json()["ok"] is True

    # Invalid subscription rejected
    r2 = client.post("/api/notifications/subscribe", json={"name": "x", "subscription": {}})
    assert r2.status_code == 400

    r3 = client.post("/api/notifications/device-token", json={
        "name": "Arjun (Owner)", "token": "fake-fcm-token-123", "platform": "android",
    })
    assert r3.status_code == 201

    cfg = client.get("/api/notifications/push-config")
    assert cfg.status_code == 200
    assert "vapid_public_key" in cfg.json()
    assert "fcm_enabled" in cfg.json()

