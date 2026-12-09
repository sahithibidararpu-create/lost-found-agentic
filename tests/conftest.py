"""Pytest configuration and fixtures."""
import os
import sys
from pathlib import Path
import pytest

# Add backend to path so 'app' is importable
BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from backend.app.main import app, ITEMS, NEGOTIATIONS
from backend.app import notifications as _notif


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def reset_state():
    """Reset in-memory storage before each test."""
    ITEMS.clear()
    NEGOTIATIONS.clear()
    _notif.NOTIFICATIONS.clear()
    _notif.PUSH_SUBSCRIPTIONS.clear()
    _notif.DEVICE_TOKENS.clear()
    yield
    ITEMS.clear()
    NEGOTIATIONS.clear()
    _notif.NOTIFICATIONS.clear()
    _notif.PUSH_SUBSCRIPTIONS.clear()
    _notif.DEVICE_TOKENS.clear()
