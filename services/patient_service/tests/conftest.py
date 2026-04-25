import pytest
from rest_framework.test import APIClient


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def patient_payload():
    return {
        "first_name":        "Ravi",
        "last_name":         "Shankar",
        "date_of_birth":     "1970-05-10",
        "gender":            "M",
        "blood_group":       "O+",
        "phone":             "9876543210",
        "ward":              "Cardiology",
        "bed_number":        "C-01",
        "assigned_doctor_id": 1,
        "diagnosis":         "Hypertension",
    }
