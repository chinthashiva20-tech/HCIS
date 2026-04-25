"""
inter_service/http_clients/appointment_client.py

HTTP client for appointment_service (FastAPI, port 8004).
Used by:
  - report_service: appointment trend analytics, doctor workload
  - payment_service: get appointment details when creating invoice
"""

from .base import BaseServiceClient


class AppointmentServiceClient(BaseServiceClient):

    def __init__(self, base_url: str):
        super().__init__(base_url, service_name="appointment_service")

    async def get_appointment(self, appointment_id: int) -> dict | None:
        """
        GET /appointments/{appointment_id}
        Called by:
          - payment_service: enrich invoice with appointment details
        """
        return await self.get(f"/appointments/{appointment_id}")

    async def list_appointments(
        self,
        page_size: int = 500,
        status: str = None,
        department: str = None,
        appointment_date: str = None,
    ) -> dict | None:
        """
        GET /appointments/?page_size=500
        Called by:
          - report_service: appointment trend analysis
          - report_service: staff workload (count per doctor)
        """
        params = {"page_size": page_size}
        if status:
            params["status"] = status
        if department:
            params["department"] = department
        if appointment_date:
            params["appointment_date"] = appointment_date
        return await self.get("/appointments/", params=params)

    async def get_appointments_by_doctor(
        self, doctor_id: int, appt_date: str = None
    ) -> dict | None:
        """
        GET /appointments/by-doctor/{doctor_id}?appt_date=...
        Called by:
          - report_service: per-doctor appointment load
        """
        params = {}
        if appt_date:
            params["appt_date"] = appt_date
        return await self.get(f"/appointments/by-doctor/{doctor_id}", params=params)

    async def get_appointments_by_patient(self, patient_id: int) -> dict | None:
        """
        GET /appointments/by-patient/{patient_id}
        Called by:
          - report_service: full patient journey (admits + appointments + payments)
        """
        return await self.get(f"/appointments/by-patient/{patient_id}")

    async def get_today_appointments(self) -> dict | None:
        """
        GET /appointments/today
        Called by:
          - report_service: real-time daily dashboard
        """
        return await self.get("/appointments/today")

    async def get_available_slots(self, doctor_id: int, appt_date: str) -> dict | None:
        """
        GET /appointments/available-slots/search?doctor_id=1&appt_date=2026-04-25
        Called by:
          - report_service: slot utilisation analytics
        """
        return await self.get(
            "/appointments/available-slots/search",
            params={"doctor_id": doctor_id, "appt_date": appt_date},
        )
