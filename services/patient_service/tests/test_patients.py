"""
tests/test_patients.py
Django pytest tests for Patient Service endpoints.
Uses pytest-django with SQLite for fast in-memory testing.
RabbitMQ publish calls are mocked.
"""

import pytest
from unittest.mock import patch
from rest_framework import status


# ── Admit ─────────────────────────────────────────────────────────────────────

@pytest.mark.django_db
@patch("apps.patients.views.publish_event")
def test_admit_patient(mock_pub, api_client, patient_payload):
    resp = api_client.post("/patients/", patient_payload, format="json")
    assert resp.status_code == status.HTTP_201_CREATED
    data = resp.json()
    assert data["patient_id"].startswith("P")
    assert data["status"] == "admitted"
    mock_pub.assert_called_once_with("patient.admitted", pytest.approx(dict, abs=False))


@pytest.mark.django_db
@patch("apps.patients.views.publish_event")
def test_patient_id_auto_generated(mock_pub, api_client, patient_payload):
    r1 = api_client.post("/patients/", patient_payload, format="json")
    p2 = {**patient_payload, "phone": "9000000001"}
    r2 = api_client.post("/patients/", p2, format="json")
    assert r1.json()["patient_id"] != r2.json()["patient_id"]


@pytest.mark.django_db
def test_admit_missing_required_fields(api_client):
    resp = api_client.post("/patients/", {"first_name": "Only"}, format="json")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_admit_invalid_phone(api_client, patient_payload):
    patient_payload["phone"] = "not-a-number"
    resp = api_client.post("/patients/", patient_payload, format="json")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


# ── List + Search ─────────────────────────────────────────────────────────────

@pytest.mark.django_db
@patch("apps.patients.views.publish_event")
def test_list_patients(mock_pub, api_client, patient_payload):
    api_client.post("/patients/", patient_payload, format="json")
    resp = api_client.get("/patients/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["count"] >= 1


@pytest.mark.django_db
@patch("apps.patients.views.publish_event")
def test_search_by_name(mock_pub, api_client, patient_payload):
    api_client.post("/patients/", patient_payload, format="json")
    resp = api_client.get("/patients/?search=Ravi")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["count"] >= 1


@pytest.mark.django_db
@patch("apps.patients.views.publish_event")
def test_filter_by_ward(mock_pub, api_client, patient_payload):
    api_client.post("/patients/", patient_payload, format="json")
    resp = api_client.get("/patients/?ward=Cardiology")
    assert resp.json()["count"] >= 1
    for r in resp.json()["results"]:
        assert r["ward"] == "Cardiology"


@pytest.mark.django_db
@patch("apps.patients.views.publish_event")
def test_filter_by_status(mock_pub, api_client, patient_payload):
    api_client.post("/patients/", patient_payload, format="json")
    resp = api_client.get("/patients/?status=admitted")
    for r in resp.json()["results"]:
        assert r["status"] == "admitted"


# ── Retrieve + Update ─────────────────────────────────────────────────────────

@pytest.mark.django_db
@patch("apps.patients.views.publish_event")
def test_get_patient(mock_pub, api_client, patient_payload):
    created = api_client.post("/patients/", patient_payload, format="json").json()
    resp = api_client.get(f"/patients/{created['id']}/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["patient_id"] == created["patient_id"]


@pytest.mark.django_db
def test_get_nonexistent_patient(api_client):
    resp = api_client.get("/patients/99999/")
    assert resp.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
@patch("apps.patients.views.publish_event")
def test_partial_update_status(mock_pub, api_client, patient_payload):
    created = api_client.post("/patients/", patient_payload, format="json").json()
    resp = api_client.patch(
        f"/patients/{created['id']}/",
        {"status": "stable", "notes": "Improving"},
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["status"] == "stable"


# ── Discharge ─────────────────────────────────────────────────────────────────

@pytest.mark.django_db
@patch("apps.patients.views.publish_event")
def test_discharge_patient(mock_pub, api_client, patient_payload):
    created = api_client.post("/patients/", patient_payload, format="json").json()
    resp = api_client.post(f"/patients/{created['id']}/discharge/")
    assert resp.status_code == status.HTTP_200_OK
    data = resp.json()
    assert data["status"] == "discharged"
    assert data["discharged_at"] is not None
    # Both admitted + discharged events must be published
    events = [c[0][0] for c in mock_pub.call_args_list]
    assert "patient.admitted"    in events
    assert "patient.discharged"  in events


@pytest.mark.django_db
@patch("apps.patients.views.publish_event")
def test_discharge_already_discharged(mock_pub, api_client, patient_payload):
    created = api_client.post("/patients/", patient_payload, format="json").json()
    api_client.post(f"/patients/{created['id']}/discharge/")
    resp = api_client.post(f"/patients/{created['id']}/discharge/")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "already discharged" in resp.json()["detail"]


# ── Critical ──────────────────────────────────────────────────────────────────

@pytest.mark.django_db
@patch("apps.patients.views.publish_event")
def test_critical_patients_list(mock_pub, api_client, patient_payload):
    created = api_client.post("/patients/", patient_payload, format="json").json()
    api_client.patch(f"/patients/{created['id']}/", {"status": "critical"}, format="json")
    resp = api_client.get("/patients/critical/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["count"] >= 1
    assert all(p["status"] == "critical" for p in resp.json()["patients"])


# ── Treatments ────────────────────────────────────────────────────────────────

@pytest.mark.django_db
@patch("apps.patients.views.publish_event")
def test_add_treatment(mock_pub, api_client, patient_payload):
    created = api_client.post("/patients/", patient_payload, format="json").json()
    resp = api_client.post(
        f"/patients/{created['patient_id']}/treatments/",
        {"doctor_id": 1, "treatment": "Amlodipine 5mg", "prescription": "Once daily"},
        format="json",
    )
    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.json()["treatment"] == "Amlodipine 5mg"


@pytest.mark.django_db
@patch("apps.patients.views.publish_event")
def test_list_treatments(mock_pub, api_client, patient_payload):
    created = api_client.post("/patients/", patient_payload, format="json").json()
    api_client.post(
        f"/patients/{created['patient_id']}/treatments/",
        {"doctor_id": 1, "treatment": "ECG monitoring"},
        format="json",
    )
    resp = api_client.get(f"/patients/{created['patient_id']}/treatments/")
    assert resp.status_code == status.HTTP_200_OK
    assert len(resp.json()) >= 1


@pytest.mark.django_db
@patch("apps.patients.views.publish_event")
def test_treatment_for_nonexistent_patient(mock_pub, api_client):
    resp = api_client.post(
        "/patients/P99999/treatments/",
        {"doctor_id": 1, "treatment": "Test"},
        format="json",
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


# ── Pagination ────────────────────────────────────────────────────────────────

@pytest.mark.django_db
@patch("apps.patients.views.publish_event")
def test_pagination_fields(mock_pub, api_client, patient_payload):
    api_client.post("/patients/", patient_payload, format="json")
    resp = api_client.get("/patients/")
    data = resp.json()
    assert "count"        in data
    assert "total_pages"  in data
    assert "current_page" in data
    assert "results"      in data
