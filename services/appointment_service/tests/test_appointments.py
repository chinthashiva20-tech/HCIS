"""
tests/test_appointment_service.py
Tests for booking, slot locking, status transitions, available slots.
"""

import pytest
from datetime import date, timedelta
from unittest.mock import AsyncMock, patch, MagicMock
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.database import Base, get_db

TEST_DB_URL = "sqlite:///./test_appointments.db"
engine      = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False})
TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base.metadata.create_all(bind=engine)


def override_get_db():
    db = TestSession()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)

FUTURE_DATE = str(date.today() + timedelta(days=5))

BASE_APPT = {
    "patient_id":       1,
    "patient_name":     "Ravi Shankar",
    "doctor_id":        1,
    "doctor_name":      "Dr. Mehta",
    "department":       "Cardiology",
    "appointment_date": FUTURE_DATE,
    "appointment_time": "10:00:00",
    "appointment_type": "consultation",
    "reason":           "Chest pain",
}


@pytest.fixture(autouse=True)
def clean_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


# ── Book ──────────────────────────────────────────────────────────────────────

@patch("app.routes.appointments.acquire_lock", return_value=True)
@patch("app.routes.appointments.invalidate_cache")
@patch("app.routes.appointments.publish_event", new_callable=AsyncMock)
def test_book_appointment(mock_publish, mock_cache, mock_lock):
    resp = client.post("/appointments/", json=BASE_APPT)
    assert resp.status_code == 201
    data = resp.json()
    assert data["token_number"] == 1
    assert data["status"] == "pending"
    assert mock_publish.called
    assert mock_publish.call_args[0][0] == "appointment.created"


@patch("app.routes.appointments.acquire_lock", return_value=True)
@patch("app.routes.appointments.invalidate_cache")
@patch("app.routes.appointments.publish_event", new_callable=AsyncMock)
def test_token_increments(mock_publish, mock_cache, mock_lock):
    for t in ["09:00:00", "09:30:00", "10:30:00"]:
        client.post("/appointments/", json={**BASE_APPT, "appointment_time": t})
    tokens = sorted([
        r["token_number"]
        for r in client.get("/appointments/").json()["results"]
    ])
    assert tokens == [1, 2, 3]


@patch("app.routes.appointments.acquire_lock", return_value=False)
def test_redis_lock_rejected(mock_lock):
    resp = client.post("/appointments/", json=BASE_APPT)
    assert resp.status_code == 409
    assert "held" in resp.json()["detail"].lower() or "booked" in resp.json()["detail"].lower()


@patch("app.routes.appointments.acquire_lock", return_value=True)
@patch("app.routes.appointments.invalidate_cache")
@patch("app.routes.appointments.publish_event", new_callable=AsyncMock)
def test_past_date_rejected(mock_publish, mock_cache, mock_lock):
    payload = {**BASE_APPT, "appointment_date": "2020-01-01"}
    resp = client.post("/appointments/", json=payload)
    assert resp.status_code == 422


# ── List / Filter ─────────────────────────────────────────────────────────────

@patch("app.routes.appointments.acquire_lock", return_value=True)
@patch("app.routes.appointments.invalidate_cache")
@patch("app.routes.appointments.publish_event", new_callable=AsyncMock)
def test_list_appointments(mock_publish, mock_cache, mock_lock):
    client.post("/appointments/", json=BASE_APPT)
    resp = client.get("/appointments/")
    assert resp.status_code == 200
    assert resp.json()["count"] >= 1


@patch("app.routes.appointments.acquire_lock", return_value=True)
@patch("app.routes.appointments.invalidate_cache")
@patch("app.routes.appointments.publish_event", new_callable=AsyncMock)
def test_filter_by_status(mock_publish, mock_cache, mock_lock):
    client.post("/appointments/", json=BASE_APPT)
    resp = client.get("/appointments/?status=pending")
    assert resp.status_code == 200
    for r in resp.json()["results"]:
        assert r["status"] == "pending"


@patch("app.routes.appointments.acquire_lock", return_value=True)
@patch("app.routes.appointments.invalidate_cache")
@patch("app.routes.appointments.publish_event", new_callable=AsyncMock)
def test_by_doctor(mock_publish, mock_cache, mock_lock):
    client.post("/appointments/", json=BASE_APPT)
    resp = client.get("/appointments/by-doctor/1")
    assert resp.status_code == 200
    assert resp.json()["count"] >= 1


@patch("app.routes.appointments.acquire_lock", return_value=True)
@patch("app.routes.appointments.invalidate_cache")
@patch("app.routes.appointments.publish_event", new_callable=AsyncMock)
def test_by_patient(mock_publish, mock_cache, mock_lock):
    client.post("/appointments/", json=BASE_APPT)
    resp = client.get("/appointments/by-patient/1")
    assert resp.status_code == 200
    assert resp.json()["count"] >= 1


# ── Status Transitions ────────────────────────────────────────────────────────

@patch("app.routes.appointments.acquire_lock", return_value=True)
@patch("app.routes.appointments.invalidate_cache")
@patch("app.routes.appointments.publish_event", new_callable=AsyncMock)
def test_confirm(mock_publish, mock_cache, mock_lock):
    appt_id = client.post("/appointments/", json=BASE_APPT).json()["id"]
    resp = client.post(f"/appointments/{appt_id}/confirm")
    assert resp.status_code == 200
    assert resp.json()["status"] == "confirmed"


@patch("app.routes.appointments.acquire_lock", return_value=True)
@patch("app.routes.appointments.invalidate_cache")
@patch("app.routes.appointments.release_lock")
@patch("app.routes.appointments.publish_event", new_callable=AsyncMock)
def test_cancel(mock_publish, mock_release, mock_cache, mock_lock):
    appt_id = client.post("/appointments/", json=BASE_APPT).json()["id"]
    resp = client.post(f"/appointments/{appt_id}/cancel",
                       json={"cancelled_reason": "Patient request"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"
    assert mock_release.called


@patch("app.routes.appointments.acquire_lock", return_value=True)
@patch("app.routes.appointments.invalidate_cache")
@patch("app.routes.appointments.publish_event", new_callable=AsyncMock)
def test_complete(mock_publish, mock_cache, mock_lock):
    appt_id = client.post("/appointments/", json=BASE_APPT).json()["id"]
    resp = client.post(f"/appointments/{appt_id}/complete")
    assert resp.status_code == 200
    assert resp.json()["status"] == "completed"
    calls = [c[0][0] for c in mock_publish.call_args_list]
    assert "appointment.completed" in calls


@patch("app.routes.appointments.acquire_lock", return_value=True)
@patch("app.routes.appointments.invalidate_cache")
@patch("app.routes.appointments.publish_event", new_callable=AsyncMock)
def test_no_show(mock_publish, mock_cache, mock_lock):
    appt_id = client.post("/appointments/", json=BASE_APPT).json()["id"]
    resp = client.post(f"/appointments/{appt_id}/no-show")
    assert resp.status_code == 200
    assert resp.json()["status"] == "no_show"


@patch("app.routes.appointments.acquire_lock", return_value=True)
@patch("app.routes.appointments.invalidate_cache")
@patch("app.routes.appointments.publish_event", new_callable=AsyncMock)
def test_cannot_cancel_completed(mock_publish, mock_cache, mock_lock):
    appt_id = client.post("/appointments/", json=BASE_APPT).json()["id"]
    client.post(f"/appointments/{appt_id}/complete")
    resp = client.post(f"/appointments/{appt_id}/cancel", json={})
    assert resp.status_code == 400


# ── Today / Upcoming ──────────────────────────────────────────────────────────

def test_today_no_appointments():
    resp = client.get("/appointments/today")
    assert resp.status_code == 200
    assert resp.json()["total"] == 0


@patch("app.routes.appointments.acquire_lock", return_value=True)
@patch("app.routes.appointments.invalidate_cache")
@patch("app.routes.appointments.publish_event", new_callable=AsyncMock)
def test_upcoming(mock_publish, mock_cache, mock_lock):
    client.post("/appointments/", json=BASE_APPT)
    resp = client.get("/appointments/upcoming")
    assert resp.status_code == 200
    assert resp.json()["count"] >= 1
