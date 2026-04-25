from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, DateTime, Enum, Text, Boolean
from app.database import Base
import enum


class PaymentStatus(str, enum.Enum):
    pending   = "pending"
    paid      = "paid"
    failed    = "failed"
    refunded  = "refunded"
    cancelled = "cancelled"


class PaymentMethod(str, enum.Enum):
    cash         = "cash"
    card         = "card"
    upi          = "upi"
    net_banking  = "net_banking"
    insurance    = "insurance"


class Invoice(Base):
    __tablename__ = "invoices"

    id               = Column(Integer, primary_key=True, index=True)
    invoice_number   = Column(String(30), unique=True, index=True)

    # Cross-service refs (plain ints — no FK to other DBs)
    appointment_id   = Column(Integer, nullable=False, index=True)
    patient_id       = Column(Integer, nullable=False, index=True)
    patient_name     = Column(String(200))
    doctor_id        = Column(Integer, nullable=False)
    doctor_name      = Column(String(200))
    department       = Column(String(100))

    # Charges
    consultation_fee = Column(Float, default=500.0)
    lab_fee          = Column(Float, default=0.0)
    medication_fee   = Column(Float, default=0.0)
    other_fee        = Column(Float, default=0.0)
    discount         = Column(Float, default=0.0)
    tax_percent      = Column(Float, default=18.0)    # GST
    total_amount     = Column(Float, default=0.0)

    status           = Column(Enum(PaymentStatus), default=PaymentStatus.pending, index=True)
    notes            = Column(Text)
    created_at       = Column(DateTime, default=datetime.utcnow)
    updated_at       = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Payment(Base):
    __tablename__ = "payments"

    id               = Column(Integer, primary_key=True, index=True)
    payment_reference= Column(String(50), unique=True, index=True)
    invoice_id       = Column(Integer, nullable=False, index=True)
    patient_id       = Column(Integer, nullable=False, index=True)

    amount           = Column(Float, nullable=False)
    method           = Column(Enum(PaymentMethod), nullable=False)
    status           = Column(Enum(PaymentStatus), default=PaymentStatus.pending)
    transaction_id   = Column(String(100))             # gateway txn id
    gateway_response = Column(Text)                    # raw gateway JSON
    is_refunded      = Column(Boolean, default=False)
    refund_amount    = Column(Float, default=0.0)
    refund_reason    = Column(Text)

    paid_at          = Column(DateTime, nullable=True)
    created_at       = Column(DateTime, default=datetime.utcnow)
    updated_at       = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
