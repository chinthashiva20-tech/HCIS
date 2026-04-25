"""
inter_service/http_clients/staff_client.py

HTTP client for staff_service (Django, port 8003).
Used by:
  - appointment_service: fetch doctor's available slots before booking
  - report_service: fetch all doctors for workload analysis
"""

from .base import BaseServiceClient


class StaffServiceClient(BaseServiceClient):
    """
    Typed client for staff_service REST API.
    staff_service is Django — all URLs require trailing slash.
    """

    def __init__(self, base_url: str):
        super().__init__(base_url, service_name="staff_service")

    async def get_staff(self, staff_id: int) -> dict | None:
        """
        GET /staff/{staff_id}/
        Returns staff detail with schedules + available slots.

        Called by:
          - appointment_service: verify doctor exists + get department
        """
        return await self.get(f"/staff/{staff_id}/")

    async def get_doctor_slots(self, staff_id: int) -> list | None:
        """
        GET /staff/{staff_id}/slots/
        Returns active available slot windows for a doctor.

        Called by:
          - appointment_service: generate all possible time slots
            for a given doctor on a given date
        """
        result = await self.get(f"/staff/{staff_id}/slots/")
        # Django DRF returns a list directly here
        return result if isinstance(result, list) else None

    async def get_all_doctors(self, department: str = None) -> dict | None:
        """
        GET /staff/doctors/?department=Cardiology
        Returns all active doctors, optionally filtered by department.

        Called by:
          - appointment_service: build doctor selection list
          - report_service: workload analysis across all doctors
        """
        params = {}
        if department:
            params["department"] = department
        return await self.get("/staff/doctors/", params=params)

    async def get_schedule(self, staff_id: int) -> dict | None:
        """
        GET /staff/{staff_id}/schedule/
        Returns weekly schedule for a staff member.

        Called by:
          - appointment_service: check if doctor is on leave on requested day
        """
        return await self.get(f"/staff/{staff_id}/schedule/")

    async def get_on_duty(self) -> dict | None:
        """
        GET /staff/on-duty/
        Returns all staff currently on duty today.

        Called by:
          - report_service: real-time staffing metrics
        """
        return await self.get("/staff/on-duty/")

    async def list_staff(
        self,
        role: str = None,
        department: str = None,
        is_active: bool = True,
    ) -> dict | None:
        """
        GET /staff/?role=doctor&department=Cardiology
        Called by:
          - report_service: staff distribution analytics
        """
        params = {}
        if role:
            params["role"] = role
        if department:
            params["department"] = department
        if is_active is not None:
            params["is_active"] = str(is_active).lower()
        return await self.get("/staff/", params=params)
