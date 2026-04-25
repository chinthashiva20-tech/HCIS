"""
tests/test_payment_service.py
Tests for invoice creation, payment processing, refunds and summaries.
"""

import pytest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.database import Base, get_db

TEST_DB_URL = "sqlite:///./test_payments.db"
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

INVOICE_PAYLOAD = {
    "appointment_id":   101,
    "patient_id":       1,
    "patient_name":     "Ravi Shankar",
    "doctor_id":        1,
    "doctor_name":      "Dr. Mehta",
    "department":       "Cardiology",
    "consultation_fee": 500.0,
    "lab_fee":          200.0,
    "medication_fee":   150.0,
    "other_fee":        0.0,
    "discount":         50.0,
    "tax_percent":      18.0,
}


@pytest.fixture(autouse=True)
def clean_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


def _create_invoice(appt_id=101):
    return client.post("/payments/invoices", json={**INVOICE_PAYLOAD, "appointment_id": appt_id})


# ── Invoice ───────────────────────────────────────────────────────────────────

def test_create_invoice():
    resp = _create_invoice()
    assert resp.status_code == 201
    data = resp.json()
    assert data["invoice_number"].startswith("INV")
    assert data["status"] == "pending"
    # Total = (500+200+150+0-50) * 1.18 = 800 * 1.18 = 944.0
    assert data["total_amount"] == pytest.approx(944.0, 0.01)


def test_duplicate_invoice_rejected():
    _create_invoice(appt_id=202)
    resp = _create_invoice(appt_id=202)
    assert resp.status_code == 400
    assert "already exists" in resp.json()["detail"]


def test_list_invoices():
    _create_invoice(appt_id=301)
    resp = client.get("/payments/invoices")
    assert resp.status_code == 200
    assert len(resp.json()) >= 1


def test_get_invoice_by_id():
    created = _create_invoice(appt_id=401).json()
    resp = client.get(f"/payments/invoices/{created['id']}")
    assert resp.status_code == 200
    assert resp.json()["invoice_number"] == created["invoice_number"]


def test_get_invoice_by_appointment():
    _create_invoice(appt_id=501)
    resp = client.get("/payments/invoices/by-appointment/501")
    assert resp.status_code == 200
    assert resp.json()["appointment_id"] == 501


def test_invoice_not_found():
    resp = client.get("/payments/invoices/99999")
    assert resp.status_code == 404


# ── Payment ───────────────────────────────────────────────────────────────────

@patch("app.routes.payments.publish_event", new_callable=AsyncMock)
def test_make_payment(mock_publish):
    invoice = _create_invoice(appt_id=601).json()
    resp = client.post("/payments/pay", json={
        "invoice_id": invoice["id"],
        "patient_id": 1,
        "amount": invoice["total_amount"],
        "method": "upi",
    })
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "paid"
    assert data["payment_reference"].startswith("PAY-")
    assert data["transaction_id"].startswith("TXN-")
    assert mock_publish.called
    assert mock_publish.call_args[0][0] == "payment.completed"


@patch("app.routes.payments.publish_event", new_callable=AsyncMock)
def test_pay_already_paid_invoice(mock_publish):
    invoice = _create_invoice(appt_id=701).json()
    pay_payload = {"invoice_id": invoice["id"], "patient_id": 1,
                   "amount": invoice["total_amount"], "method": "cash"}
    client.post("/payments/pay", json=pay_payload)
    resp = client.post("/payments/pay", json=pay_payload)
    assert resp.status_code == 400
    assert "already paid" in resp.json()["detail"]


@patch("app.routes.payments.publish_event", new_callable=AsyncMock)
def test_pay_nonexistent_invoice(mock_publish):
    resp = client.post("/payments/pay", json={
        "invoice_id": 99999, "patient_id": 1, "amount": 500.0, "method": "card"
    })
    assert resp.status_code == 404


def test_list_payments():
    resp = client.get("/payments/payments")
    assert resp.status_code == 200


# ── Refund ────────────────────────────────────────────────────────────────────

@patch("app.routes.payments.publish_event", new_callable=AsyncMock)
def test_refund_payment(mock_publish):
    invoice = _create_invoice(appt_id=801).json()
    payment = client.post("/payments/pay", json={
        "invoice_id": invoice["id"], "patient_id": 1,
        "amount": invoice["total_amount"], "method": "card",
    }).json()
    resp = client.post(f"/payments/payments/{payment['id']}/refund", json={
        "refund_amount": 200.0,
        "refund_reason": "Patient cancelled",
    })
    assert resp.status_code == 200
    assert resp.json()["is_refunded"] is True
    assert resp.json()["refund_amount"] == 200.0
    calls = [c[0][0] for c in mock_publish.call_args_list]
    assert "payment.refunded" in calls


@patch("app.routes.payments.publish_event", new_callable=AsyncMock)
def test_refund_exceeds_amount(mock_publish):
    invoice = _create_invoice(appt_id=901).json()
    payment = client.post("/payments/pay", json={
        "invoice_id": invoice["id"], "patient_id": 1,
        "amount": invoice["total_amount"], "method": "card",
    }).json()
    resp = client.post(f"/payments/payments/{payment['id']}/refund", json={
        "refund_amount": 99999.0,
        "refund_reason": "Too much",
    })
    assert resp.status_code == 400
    assert "exceeds" in resp.json()["detail"]


# ── Summary ───────────────────────────────────────────────────────────────────

@patch("app.routes.payments.publish_event", new_callable=AsyncMock)
def test_patient_payment_summary(mock_publish):
    invoice = _create_invoice(appt_id=1001).json()
    client.post("/payments/pay", json={
        "invoice_id": invoice["id"], "patient_id": 1,
        "amount": invoice["total_amount"], "method": "net_banking",
    })
    resp = client.get("/payments/summary/by-patient/1")
    assert resp.status_code == 200
    data = resp.json()
    assert data["patient_id"] == 1
    assert data["total_paid"] > 0
    assert data["total_invoices"] >= 1
