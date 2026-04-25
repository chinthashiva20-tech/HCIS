"""
inter_service/event_contracts/events.py

Typed event contracts for every RabbitMQ message published in HMS.
Each event has:
  - A Pydantic schema (validated on publish + parse on consume)
  - A routing key (used by RabbitMQ topic exchange)
  - Documentation of who publishes and who consumes it

Exchange:  hms.events  (topic, durable)
"""

from __future__ import annotations
from pydantic import BaseModel
from datetime import datetime
from typing import Optional


# ── Routing Keys (used as RabbitMQ routing_key) ───────────────────────────────

class RoutingKey:
    PATIENT_ADMITTED       = "patient.admitted"
    PATIENT_DISCHARGED     = "patient.discharged"
    APPOINTMENT_CREATED    = "appointment.created"
    APPOINTMENT_COMPLETED  = "appointment.completed"
    APPOINTMENT_CANCELLED  = "appointment.cancelled"
    PAYMENT_COMPLETED      = "payment.completed"
    PAYMENT_REFUNDED       = "payment.refunded"


# ── Patient Events ────────────────────────────────────────────────────────────

class PatientAdmittedEvent(BaseModel):
    """
    Publisher:  patient_service  (Django)
    Consumers:  report_service
    Trigger:    POST /patients/ (admit) or POST /patients/import-csv/

    Purpose: report_service tracks admission counts and ward-level
             analytics in real time without polling patient_service.
    """
    patient_id:  str
    ward:        str
    admitted_at: str        # ISO datetime string


class PatientDischargedEvent(BaseModel):
    """
    Publisher:  patient_service  (Django)
    Consumers:  report_service
    Trigger:    POST /patients/<id>/discharge/

    Purpose: report_service updates stay-duration calculations
             and discharge rate analytics.
    """
    patient_id:    str
    discharged_at: str


# ── Appointment Events ────────────────────────────────────────────────────────

class AppointmentCreatedEvent(BaseModel):
    """
    Publisher:  appointment_service  (FastAPI)
    Consumers:  payment_service, report_service
    Trigger:    POST /appointments/ (successful booking)

    payment_service: auto-creates a pending invoice on receipt.
    report_service:  tracks booking volumes and doctor demand.
    """
    appointment_id:   int
    patient_id:       int
    patient_name:     str
    doctor_id:        int
    doctor_name:      str
    department:       str
    appointment_date: str   # YYYY-MM-DD
    appointment_time: str   # HH:MM
    appointment_type: str


class AppointmentCompletedEvent(BaseModel):
    """
    Publisher:  appointment_service  (FastAPI)
    Consumers:  report_service
    Trigger:    POST /appointments/<id>/complete

    report_service: updates completion rate and workload metrics.
    """
    appointment_id: int
    patient_id:     int
    doctor_id:      int
    department:     str


class AppointmentCancelledEvent(BaseModel):
    """
    Publisher:  appointment_service  (FastAPI)
    Consumers:  payment_service, report_service
    Trigger:    POST /appointments/<id>/cancel

    payment_service: cancels pending invoice if payment not yet made.
    report_service:  tracks cancellation rates.
    """
    appointment_id: int
    patient_id:     int
    reason:         Optional[str] = None


# ── Payment Events ────────────────────────────────────────────────────────────

class PaymentCompletedEvent(BaseModel):
    """
    Publisher:  payment_service  (FastAPI)
    Consumers:  report_service
    Trigger:    POST /payments/pay

    report_service: revenue analytics — updates collection totals
                    and triggers CloudWatch revenue metrics.
    """
    payment_id:     int
    invoice_id:     int
    appointment_id: int
    patient_id:     int
    patient_name:   Optional[str]
    amount:         float
    method:         str         # cash | card | upi | net_banking | insurance
    transaction_id: str
    department:     Optional[str]


class PaymentRefundedEvent(BaseModel):
    """
    Publisher:  payment_service  (FastAPI)
    Consumers:  report_service
    Trigger:    POST /payments/<id>/refund

    report_service: updates net revenue by subtracting refund amounts.
    """
    payment_id:    int
    patient_id:    int
    refund_amount: float
    reason:        Optional[str]
