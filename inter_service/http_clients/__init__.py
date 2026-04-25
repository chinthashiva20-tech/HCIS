"""
inter_service/http_clients/__init__.py
Single import point for all typed service clients.

Usage in appointment_service:
    from inter_service.http_clients import StaffServiceClient
    staff_client = StaffServiceClient(settings.STAFF_SERVICE_URL)
    slots = await staff_client.get_doctor_slots(doctor_id)

Usage in report_service:
    from inter_service.http_clients import (
        PatientServiceClient, StaffServiceClient,
        AppointmentServiceClient, PaymentServiceClient,
    )
"""

from .base import BaseServiceClient, ServiceUnavailableError
from .patient_client import PatientServiceClient
from .staff_client import StaffServiceClient
from .appointment_client import AppointmentServiceClient
from .payment_client import PaymentServiceClient
from .user_client import UserServiceClient

__all__ = [
    "BaseServiceClient",
    "ServiceUnavailableError",
    "PatientServiceClient",
    "StaffServiceClient",
    "AppointmentServiceClient",
    "PaymentServiceClient",
    "UserServiceClient",
]
