import pytest
from rest_framework.test import APIClient


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def staff_payload():
    return {
        "first_name":    "Rajesh",
        "last_name":     "Mehta",
        "role":          "doctor",
        "specialisation":"Cardiology",
        "department":    "Cardiology",
        "phone":         "9001234567",
        "email":         "rmehta@hms.com",
    }


@pytest.fixture
def nurse_payload():
    return {
        "first_name": "Asha",
        "last_name":  "Nair",
        "role":       "nurse",
        "department": "ICU",
        "phone":      "9009988776",
        "email":      "anair@hms.com",
    }
