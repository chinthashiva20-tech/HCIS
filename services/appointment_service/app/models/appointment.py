from datetime import datetime, date, time
from sqlalchemy import Column, Integer, String, Date, Time, DateTime, Text, Boolean, Enum, UniqueConstraint
from app.database import Base
import enum


class AppointmentStatus(str, enum.Enum):
    pending = "pending"
    confirmed = "confirmed"
    cancelled = "cancelled"
    completed = "completed"
    no_show = "no_show"


class AppointmentType(str, enum.Enum):
    consultation = "consultation"
    follow_up = "follow_up"
    emergency = "emergency"
    routine_checkup = "routine_checkup"
    lab_test = "lab_test"
    surgery = "surgery"


class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(Integer, primary_key=True, index=True)

    # Cross-service references (stored as plain integers — no FK constraint)
    patient_id = Column(Integer, nullable=False, index=True)        # patient_service
    patient_name = Column(String(200))                              # denormalised snapshot
    doctor_id = Column(Integer, nullable=False, index=True)         # staff_service
    doctor_name = Column(String(200))                               # denormalised snapshot
    department = Column(String(100), nullable=False)

    appointment_date = Column(Date, nullable=False, index=True)
    appointment_time = Column(Time, nullable=False)
    duration_minutes = Column(Integer, default=30)
    appointment_type = Column(Enum(AppointmentType), default=AppointmentType.consultation)
    reason = Column(Text)
    notes = Column(Text)

    status = Column(Enum(AppointmentStatus), default=AppointmentStatus.pending, index=True)
    cancelled_reason = Column(Text)
    token_number = Column(Integer, default=0)

    booked_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("doctor_id", "appointment_date", "appointment_time",
                         name="uq_doctor_slot"),
    )
