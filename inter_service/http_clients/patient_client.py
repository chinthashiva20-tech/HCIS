"""
inter_service/http_clients/patient_client.py

HTTP client for patient_service (Django, port 8002).
Used by:
  - appointment_service: verify patient exists before booking
  - report_service: fetch all patients for analytics
"""

from .base import BaseServiceClient


class PatientServiceClient(BaseServiceClient):
    """
    Typed client for patient_service REST API.
    Handles Django's trailing slash requirement automatically.
    """

    def __init__(self, base_url: str):
        super().__init__(base_url, service_name="patient_service")

    async def get_patient(self, patient_id: str) -> dict | None:
        """
        GET /patients/{patient_id}/
        Returns patient dict or None if not found.

        Called by:
          - appointment_service before booking to validate patient exists
          - report_service to build patient name in analytics
        """
        return await self.get(f"/patients/{patient_id}/")

    async def get_patient_by_db_id(self, db_id: int) -> dict | None:
        """GET /patients/{db_id}/ — fetch by database primary key."""
        return await self.get(f"/patients/{db_id}/")

    async def list_patients(
        self,
        page_size: int = 100,
        status: str = None,
        ward: str = None,
        search: str = None,
    ) -> dict | None:
        """
        GET /patients/?page_size=100&status=...
        Returns paginated patient list.

        Called by:
          - report_service: department analytics, daily trend computation
        """
        params = {"page_size": page_size}
        if status:
            params["status"] = status
        if ward:
            params["ward"] = ward
        if search:
            params["search"] = search
        return await self.get("/patients/", params=params)

    async def get_critical_patients(self) -> dict | None:
        """
        GET /patients/critical/
        Returns all patients with status=critical.

        Called by:
          - report_service: critical patient count for CloudWatch metrics
        """
        return await self.get("/patients/critical/")

    async def get_treatments(self, patient_id: str) -> list | None:
        """
        GET /patients/{patient_id}/treatments/
        Returns full treatment history for a patient.

        Called by:
          - report_service: build comprehensive patient history report
        """
        return await self.get(f"/patients/{patient_id}/treatments/")
