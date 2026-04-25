from pydantic import BaseModel
from datetime import datetime
from typing import Optional
from app.models.payment import PaymentStatus, PaymentMethod


class InvoiceCreate(BaseModel):
    appointment_id:   int
    patient_id:       int
    patient_name:     str
    doctor_id:        int
    doctor_name:      str
    department:       str
    consultation_fee: float = 500.0
    lab_fee:          float = 0.0
    medication_fee:   float = 0.0
    other_fee:        float = 0.0
    discount:         float = 0.0
    tax_percent:      float = 18.0
    notes:            Optional[str] = None


class InvoiceResponse(BaseModel):
    id:               int
    invoice_number:   str
    appointment_id:   int
    patient_id:       int
    patient_name:     Optional[str]
    doctor_id:        int
    doctor_name:      Optional[str]
    department:       Optional[str]
    consultation_fee: float
    lab_fee:          float
    medication_fee:   float
    other_fee:        float
    discount:         float
    tax_percent:      float
    total_amount:     float
    status:           PaymentStatus
    notes:            Optional[str]
    created_at:       datetime

    model_config = {"from_attributes": True}


class PaymentCreate(BaseModel):
    invoice_id: int
    patient_id: int
    amount:     float
    method:     PaymentMethod


class PaymentResponse(BaseModel):
    id:                int
    payment_reference: str
    invoice_id:        int
    patient_id:        int
    amount:            float
    method:            PaymentMethod
    status:            PaymentStatus
    transaction_id:    Optional[str]
    is_refunded:       bool
    refund_amount:     float
    paid_at:           Optional[datetime]
    created_at:        datetime

    model_config = {"from_attributes": True}


class RefundRequest(BaseModel):
    refund_amount: float
    refund_reason: str
