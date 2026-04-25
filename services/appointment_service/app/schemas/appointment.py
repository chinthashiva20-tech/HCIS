from pydantic import BaseModel, field_validator
from datetime import date, time, datetime
from typing import Optional
from app.models.appointment import AppointmentStatus, AppointmentType


class AppointmentCreate(BaseModel):
    patient_id: int
    patient_name: str
    doctor_id: int
    doctor_name: str
    department: str
    appointment_date: date
    appointment_time: time
    duration_minutes: int = 30
    appointment_type: AppointmentType = AppointmentType.consultation
    reason: Optional[str] = None
    notes: Optional[str] = None

    @field_validator("appointment_date")
    @classmethod
    def must_be_future(cls, v):
        if v < date.today():
            raise ValueError("Cannot book an appointment in the past.")
        return v


class AppointmentUpdate(BaseModel):
    appointment_date: Optional[date] = None
    appointment_time: Optional[time] = None
    reason: Optional[str] = None
    notes: Optional[str] = None
    duration_minutes: Optional[int] = None


class AppointmentResponse(BaseModel):
    id: int
    token_number: int
    patient_id: int
    patient_name: Optional[str]
    doctor_id: int
    doctor_name: Optional[str]
    department: str
    appointment_date: date
    appointment_time: time
    duration_minutes: int
    appointment_type: AppointmentType
    reason: Optional[str]
    notes: Optional[str]
    status: AppointmentStatus
    cancelled_reason: Optional[str]
    booked_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CancelRequest(BaseModel):
    cancelled_reason: Optional[str] = None


class TodaySummary(BaseModel):
    date: str
    total: int
    pending: int
    confirmed: int
    completed: int
    appointments: list[AppointmentResponse]


class SlotInfo(BaseModel):
    time: str
    available: bool
    held: bool = False


class AvailableSlotsResponse(BaseModel):
    doctor_id: int
    date: str
    total_slots: int
    booked: int
    held: int
    open: int
    source: str
    slots: list[SlotInfo]
