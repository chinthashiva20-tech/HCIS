"""
inter_service/http_clients/payment_client.py

HTTP client for payment_service (FastAPI, port 8005).
Used by:
  - report_service: revenue analytics, billing summaries
"""

from .base import BaseServiceClient


class PaymentServiceClient(BaseServiceClient):

    def __init__(self, base_url: str):
        super().__init__(base_url, service_name="payment_service")

    async def list_invoices(
        self,
        page_size: int = 500,
        status: str = None,
        patient_id: int = None,
    ) -> list | None:
        """
        GET /payments/invoices?page_size=500
        Called by:
          - report_service: revenue analytics (billed, paid, pending)
        """
        params = {"page_size": page_size}
        if status:
            params["status"] = status
        if patient_id:
            params["patient_id"] = patient_id
        result = await self.get("/payments/invoices", params=params)
        return result if isinstance(result, list) else None

    async def list_payments(
        self,
        page_size: int = 500,
        patient_id: int = None,
    ) -> list | None:
        """
        GET /payments/payments?page_size=500
        Called by:
          - report_service: collection rate, method breakdown analysis
        """
        params = {"page_size": page_size}
        if patient_id:
            params["patient_id"] = patient_id
        result = await self.get("/payments/payments", params=params)
        return result if isinstance(result, list) else None

    async def get_invoice_by_appointment(self, appointment_id: int) -> dict | None:
        """
        GET /payments/invoices/by-appointment/{appointment_id}
        Called by:
          - report_service: link appointment to payment for full patient journey
        """
        return await self.get(f"/payments/invoices/by-appointment/{appointment_id}")

    async def get_patient_summary(self, patient_id: int) -> dict | None:
        """
        GET /payments/summary/by-patient/{patient_id}
        Called by:
          - report_service: per-patient financial summary report
        """
        return await self.get(f"/payments/summary/by-patient/{patient_id}")
