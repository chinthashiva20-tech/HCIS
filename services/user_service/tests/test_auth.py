"""
tests/test_user_service.py
Tests for registration, login, token refresh and validation.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.database import Base, get_db

# ── In-memory SQLite for tests ────────────────────────────────────────────────
TEST_DB_URL = "sqlite:///./test_users.db"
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


@pytest.fixture(autouse=True)
def clean_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


# ── Registration ──────────────────────────────────────────────────────────────

def test_register_success():
    resp = client.post("/auth/register", json={
        "full_name": "Ravi Shankar",
        "email": "ravi@hms.com",
        "password": "secure123",
        "role": "patient",
    })
    assert resp.status_code == 201
    assert resp.json()["email"] == "ravi@hms.com"


def test_register_duplicate_email():
    payload = {"full_name": "A", "email": "dup@hms.com", "password": "pass", "role": "patient"}
    client.post("/auth/register", json=payload)
    resp = client.post("/auth/register", json=payload)
    assert resp.status_code == 400
    assert "already registered" in resp.json()["detail"]


def test_register_all_roles():
    for role in ["admin", "doctor", "nurse", "receptionist", "patient"]:
        resp = client.post("/auth/register", json={
            "full_name": f"User {role}", "email": f"{role}@hms.com",
            "password": "pass123", "role": role,
        })
        assert resp.status_code == 201, f"Failed for role: {role}"


# ── Login ─────────────────────────────────────────────────────────────────────

def test_login_success():
    client.post("/auth/register", json={
        "full_name": "Dr Mehta", "email": "mehta@hms.com",
        "password": "pass123", "role": "doctor",
    })
    resp = client.post("/auth/login", json={"email": "mehta@hms.com", "password": "pass123"})
    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "bearer"


def test_login_wrong_password():
    client.post("/auth/register", json={
        "full_name": "Test", "email": "test@hms.com",
        "password": "correct", "role": "patient",
    })
    resp = client.post("/auth/login", json={"email": "test@hms.com", "password": "wrong"})
    assert resp.status_code == 401


def test_login_unknown_email():
    resp = client.post("/auth/login", json={"email": "nobody@hms.com", "password": "pass"})
    assert resp.status_code == 401


# ── Token Validate ────────────────────────────────────────────────────────────

def test_validate_token():
    client.post("/auth/register", json={
        "full_name": "Admin", "email": "admin@hms.com",
        "password": "admin123", "role": "admin",
    })
    login_resp = client.post("/auth/login", json={"email": "admin@hms.com", "password": "admin123"})
    token = login_resp.json()["access_token"]

    resp = client.get(f"/auth/validate?token={token}")
    assert resp.status_code == 200
    assert resp.json()["valid"] is True
    assert resp.json()["role"] == "admin"


def test_validate_invalid_token():
    resp = client.get("/auth/validate?token=this.is.invalid")
    assert resp.status_code == 401


# ── Refresh ───────────────────────────────────────────────────────────────────

def test_refresh_token():
    client.post("/auth/register", json={
        "full_name": "Nurse", "email": "nurse@hms.com",
        "password": "nurse123", "role": "nurse",
    })
    login = client.post("/auth/login", json={"email": "nurse@hms.com", "password": "nurse123"})
    refresh_token = login.json()["refresh_token"]

    resp = client.post(f"/auth/refresh?token={refresh_token}")
    assert resp.status_code == 200
    assert "access_token" in resp.json()
