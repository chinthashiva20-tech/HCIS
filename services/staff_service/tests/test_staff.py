"""
tests/test_staff.py
Django pytest tests for Staff Service.
Covers CRUD, schedule management, slot availability, on-duty, by-department.
"""

import pytest
from datetime import date
from rest_framework import status


# ── Create Staff ──────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_create_doctor(api_client, staff_payload):
    resp = api_client.post("/staff/", staff_payload, format="json")
    assert resp.status_code == status.HTTP_201_CREATED
    data = resp.json()
    assert data["employee_id"].startswith("DR")
    assert data["role"] == "doctor"


@pytest.mark.django_db
def test_create_nurse(api_client, nurse_payload):
    resp = api_client.post("/staff/", nurse_payload, format="json")
    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.json()["employee_id"].startswith("NR")


@pytest.mark.django_db
def test_employee_id_auto_generated(api_client, staff_payload):
    r1 = api_client.post("/staff/", staff_payload, format="json")
    p2 = {**staff_payload, "email": "doc2@hms.com", "phone": "9000000002"}
    r2 = api_client.post("/staff/", p2, format="json")
    assert r1.json()["employee_id"] != r2.json()["employee_id"]


@pytest.mark.django_db
def test_duplicate_email_rejected(api_client, staff_payload):
    api_client.post("/staff/", staff_payload, format="json")
    resp = api_client.post("/staff/", staff_payload, format="json")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "already exists" in str(resp.json()).lower()


@pytest.mark.django_db
def test_create_staff_missing_required(api_client):
    resp = api_client.post("/staff/", {"first_name": "Only"}, format="json")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


# ── List + Filter ─────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_list_staff(api_client, staff_payload, nurse_payload):
    api_client.post("/staff/", staff_payload, format="json")
    api_client.post("/staff/", nurse_payload, format="json")
    resp = api_client.get("/staff/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["count"] >= 2


@pytest.mark.django_db
def test_filter_by_role(api_client, staff_payload, nurse_payload):
    api_client.post("/staff/", staff_payload, format="json")
    api_client.post("/staff/", nurse_payload, format="json")
    resp = api_client.get("/staff/?role=doctor")
    assert resp.status_code == status.HTTP_200_OK
    for s in resp.json()["results"]:
        assert s["role"] == "doctor"


@pytest.mark.django_db
def test_filter_by_department(api_client, staff_payload, nurse_payload):
    api_client.post("/staff/", staff_payload, format="json")
    api_client.post("/staff/", nurse_payload, format="json")
    resp = api_client.get("/staff/?department=ICU")
    assert resp.status_code == status.HTTP_200_OK
    for s in resp.json()["results"]:
        assert s["department"] == "ICU"


@pytest.mark.django_db
def test_search_by_name(api_client, staff_payload):
    api_client.post("/staff/", staff_payload, format="json")
    resp = api_client.get("/staff/?search=Rajesh")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["count"] >= 1


# ── Retrieve + Update ─────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_get_staff_detail(api_client, staff_payload):
    created = api_client.post("/staff/", staff_payload, format="json").json()
    resp = api_client.get(f"/staff/{created['id']}/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["employee_id"] == created["employee_id"]
    assert "schedules" in resp.json()
    assert "available_slots" in resp.json()


@pytest.mark.django_db
def test_get_nonexistent_staff(api_client):
    resp = api_client.get("/staff/99999/")
    assert resp.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_partial_update_staff(api_client, staff_payload):
    created = api_client.post("/staff/", staff_payload, format="json").json()
    resp = api_client.patch(
        f"/staff/{created['id']}/",
        {"specialisation": "Interventional Cardiology", "is_active": True},
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["specialisation"] == "Interventional Cardiology"


@pytest.mark.django_db
def test_deactivate_staff(api_client, staff_payload):
    created = api_client.post("/staff/", staff_payload, format="json").json()
    resp = api_client.patch(
        f"/staff/{created['id']}/",
        {"is_active": False},
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["is_active"] is False


# ── Schedule ──────────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_set_schedule(api_client, staff_payload):
    created = api_client.post("/staff/", staff_payload, format="json").json()
    resp = api_client.post(
        f"/staff/{created['id']}/schedule/",
        {"shift": "morning", "day_of_week": "mon", "ward": "Cardiology"},
        format="json",
    )
    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.json()["day_of_week"] == "mon"


@pytest.mark.django_db
def test_get_schedule(api_client, staff_payload):
    created = api_client.post("/staff/", staff_payload, format="json").json()
    api_client.post(
        f"/staff/{created['id']}/schedule/",
        {"shift": "morning", "day_of_week": "tue", "ward": "Cardiology"},
        format="json",
    )
    resp = api_client.get(f"/staff/{created['id']}/schedule/")
    assert resp.status_code == status.HTTP_200_OK
    assert len(resp.json()["schedule"]) == 1
    assert resp.json()["schedule"][0]["day_of_week"] == "tue"


@pytest.mark.django_db
def test_upsert_schedule_same_day(api_client, staff_payload):
    """Posting same day_of_week should update not duplicate."""
    created = api_client.post("/staff/", staff_payload, format="json").json()
    api_client.post(
        f"/staff/{created['id']}/schedule/",
        {"shift": "morning", "day_of_week": "wed", "ward": "Cardiology"},
        format="json",
    )
    api_client.post(
        f"/staff/{created['id']}/schedule/",
        {"shift": "evening", "day_of_week": "wed", "ward": "ICU"},
        format="json",
    )
    resp = api_client.get(f"/staff/{created['id']}/schedule/")
    # Should still be 1 entry (updated, not duplicated)
    assert len(resp.json()["schedule"]) == 1
    assert resp.json()["schedule"][0]["shift"] == "evening"


# ── Available Slots ───────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_add_available_slot(api_client, staff_payload):
    created = api_client.post("/staff/", staff_payload, format="json").json()
    resp = api_client.post(
        f"/staff/{created['id']}/slots/",
        {
            "day_of_week":            1,
            "start_time":             "09:00:00",
            "end_time":               "12:00:00",
            "slot_duration_minutes":  30,
        },
        format="json",
    )
    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.json()["start_time"] == "09:00:00"
    assert resp.json()["slot_duration_minutes"] == 30


@pytest.mark.django_db
def test_get_available_slots(api_client, staff_payload):
    created = api_client.post("/staff/", staff_payload, format="json").json()
    api_client.post(
        f"/staff/{created['id']}/slots/",
        {"day_of_week": 2, "start_time": "14:00:00",
         "end_time": "17:00:00", "slot_duration_minutes": 30},
        format="json",
    )
    resp = api_client.get(f"/staff/{created['id']}/slots/")
    assert resp.status_code == status.HTTP_200_OK
    assert len(resp.json()) >= 1


# ── On Duty Today ─────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_on_duty_today(api_client, staff_payload):
    from datetime import date
    day_map = {0:"mon",1:"tue",2:"wed",3:"thu",4:"fri",5:"sat",6:"sun"}
    today   = day_map[date.today().weekday()]

    created = api_client.post("/staff/", staff_payload, format="json").json()
    api_client.post(
        f"/staff/{created['id']}/schedule/",
        {"shift": "morning", "day_of_week": today, "ward": "Cardiology",
         "is_on_leave": False},
        format="json",
    )
    resp = api_client.get("/staff/on-duty/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["count"] >= 1
    assert str(date.today()) == resp.json()["date"]


@pytest.mark.django_db
def test_on_leave_not_in_on_duty(api_client, staff_payload):
    from datetime import date
    day_map = {0:"mon",1:"tue",2:"wed",3:"thu",4:"fri",5:"sat",6:"sun"}
    today   = day_map[date.today().weekday()]

    created = api_client.post("/staff/", staff_payload, format="json").json()
    api_client.post(
        f"/staff/{created['id']}/schedule/",
        {"shift": "morning", "day_of_week": today, "ward": "Cardiology",
         "is_on_leave": True},
        format="json",
    )
    resp = api_client.get("/staff/on-duty/")
    staff_ids = [s["id"] for s in resp.json()["staff"]]
    assert created["id"] not in staff_ids


# ── By Department ─────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_by_department(api_client, staff_payload, nurse_payload):
    api_client.post("/staff/", staff_payload, format="json")
    api_client.post("/staff/", nurse_payload, format="json")
    resp = api_client.get("/staff/by-department/")
    assert resp.status_code == status.HTTP_200_OK
    assert "Cardiology" in resp.json()
    assert "ICU" in resp.json()
    assert resp.json()["Cardiology"]["total"] >= 1


# ── Doctors Endpoint ──────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_get_all_doctors(api_client, staff_payload, nurse_payload):
    api_client.post("/staff/", staff_payload, format="json")
    api_client.post("/staff/", nurse_payload, format="json")
    resp = api_client.get("/staff/doctors/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["count"] >= 1
    for doc in resp.json()["doctors"]:
        assert doc["role"] == "doctor"


@pytest.mark.django_db
def test_get_doctors_by_department(api_client, staff_payload):
    api_client.post("/staff/", staff_payload, format="json")
    resp = api_client.get("/staff/doctors/?department=Cardiology")
    assert resp.status_code == status.HTTP_200_OK
    for doc in resp.json()["doctors"]:
        assert doc["department"] == "Cardiology"


# ── Pagination ────────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_pagination_structure(api_client, staff_payload):
    api_client.post("/staff/", staff_payload, format="json")
    resp = api_client.get("/staff/")
    data = resp.json()
    for key in ["count", "total_pages", "current_page", "results"]:
        assert key in data
