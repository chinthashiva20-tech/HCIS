"""
app/routes/payments.py — Payment Service
Full payment lifecycle with AWS SES emails, S3 receipts,
CloudWatch metrics, and Pandas billing exports.
"""

import uuid
import io
from datetime import datetime, date

import pandas as pd
import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from typing import Optional

from app.database import get_db
from app.models.payment import Invoice, Payment, PaymentStatus
from app.schemas.payment import (
    InvoiceCreate, InvoiceResponse,
    PaymentCreate, PaymentResponse,
    RefundRequest,
)
from app.services.publisher import publish_event
from app.services.aws.ses import (
    send_invoice_email, send_payment_receipt, send_refund_confirmation,
)
from app.services.aws.s3 import (
    upload_billing_export, get_receipt_presigned_url,
)
from app.services.aws.cloudwatch import (
    publish_payment_made, publish_invoice_created,
    publish_refund, publish_pending_invoices,
)

router = APIRouter()


def _calc_total(data) -> float:
    subtotal = (
        data.consultation_fee + data.lab_fee
        + data.medication_fee + data.other_fee - data.discount
    )
    return round(subtotal + subtotal * (data.tax_percent / 100), 2)


def _invoice_number(db: Session) -> str:
    return f"INV{(db.query(Invoice).count() + 1):07d}"


def _pay_ref() -> str:
    return f"PAY-{uuid.uuid4().hex[:12].upper()}"


# ── Invoices ──────────────────────────────────────────────────────────────────

@router.post("/invoices", response_model=InvoiceResponse,
             status_code=status.HTTP_201_CREATED)
def create_invoice(
    data: InvoiceCreate,
    patient_email: Optional[str] = Query(None, description="Send invoice email via SES"),
    db: Session = Depends(get_db),
):
    existing = db.query(Invoice).filter(Invoice.appointment_id == data.appointment_id).first()
    if existing:
        raise HTTPException(status_code=400, detail="Invoice already exists for this appointment.")

    invoice = Invoice(
        **data.model_dump(),
        invoice_number=_invoice_number(db),
        total_amount=_calc_total(data),
    )
    db.add(invoice)
    db.commit()
    db.refresh(invoice)

    # CloudWatch metric
    publish_invoice_created(invoice.total_amount, data.department)

    # SES invoice email
    if patient_email:
        send_invoice_email(
            to_email=patient_email,
            patient_name=data.patient_name,
            invoice_number=invoice.invoice_number,
            department=data.department,
            doctor_name=data.doctor_name,
            consultation_fee=data.consultation_fee,
            lab_fee=data.lab_fee,
            medication_fee=data.medication_fee,
            other_fee=data.other_fee,
            discount=data.discount,
            tax_percent=data.tax_percent,
            total_amount=invoice.total_amount,
        )

    return invoice


@router.get("/invoices", response_model=list[InvoiceResponse])
def list_invoices(
    patient_id: Optional[int] = None,
    status:     Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(Invoice)
    if patient_id:
        query = query.filter(Invoice.patient_id == patient_id)
    if status:
        query = query.filter(Invoice.status == status)
    return query.order_by(Invoice.created_at.desc()).all()


@router.get("/invoices/{invoice_id}", response_model=InvoiceResponse)
def get_invoice(invoice_id: int, db: Session = Depends(get_db)):
    invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    return invoice


@router.get("/invoices/by-appointment/{appointment_id}", response_model=InvoiceResponse)
def invoice_by_appointment(appointment_id: int, db: Session = Depends(get_db)):
    invoice = db.query(Invoice).filter(Invoice.appointment_id == appointment_id).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="No invoice found for this appointment.")
    return invoice


# ── Pay ───────────────────────────────────────────────────────────────────────

@router.post("/pay", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
async def make_payment(
    data: PaymentCreate,
    patient_email: Optional[str] = Query(None, description="Send receipt via SES"),
    db: Session = Depends(get_db),
):
    invoice = db.query(Invoice).filter(Invoice.id == data.invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    if invoice.status == PaymentStatus.paid:
        raise HTTPException(status_code=400, detail="Invoice is already paid.")
    if invoice.status == PaymentStatus.cancelled:
        raise HTTPException(status_code=400, detail="Invoice is cancelled.")

    txn_id  = f"TXN-{uuid.uuid4().hex[:10].upper()}"
    pay_ref = _pay_ref()
    paid_at = datetime.utcnow()

    payment = Payment(
        payment_reference=pay_ref,
        invoice_id=data.invoice_id,
        patient_id=data.patient_id,
        amount=data.amount,
        method=data.method,
        status=PaymentStatus.paid,
        transaction_id=txn_id,
        gateway_response=f'{{"status":"success","txn":"{txn_id}"}}',
        paid_at=paid_at,
    )
    db.add(payment)
    invoice.status = PaymentStatus.paid
    db.commit()
    db.refresh(payment)

    # CloudWatch metric
    publish_payment_made(data.amount, data.method, invoice.department or "General")

    # RabbitMQ event
    await publish_event("payment.completed", {
        "payment_id":    payment.id,
        "invoice_id":    payment.invoice_id,
        "appointment_id":invoice.appointment_id,
        "patient_id":    payment.patient_id,
        "patient_name":  invoice.patient_name,
        "amount":        payment.amount,
        "method":        payment.method,
        "transaction_id":txn_id,
        "department":    invoice.department,
    })

    # SES receipt email
    if patient_email:
        send_payment_receipt(
            to_email=patient_email,
            patient_name=invoice.patient_name or "Patient",
            invoice_number=invoice.invoice_number,
            payment_reference=pay_ref,
            amount=data.amount,
            method=data.method,
            transaction_id=txn_id,
            paid_at=paid_at.strftime("%Y-%m-%d %H:%M UTC"),
        )

    return payment


@router.get("/payments", response_model=list[PaymentResponse])
def list_payments(patient_id: Optional[int] = None, db: Session = Depends(get_db)):
    query = db.query(Payment)
    if patient_id:
        query = query.filter(Payment.patient_id == patient_id)
    return query.order_by(Payment.created_at.desc()).all()


@router.get("/payments/{payment_id}", response_model=PaymentResponse)
def get_payment(payment_id: int, db: Session = Depends(get_db)):
    p = db.query(Payment).filter(Payment.id == payment_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Payment not found.")
    return p


# ── Receipt Download URL ──────────────────────────────────────────────────────

@router.get("/payments/{payment_id}/receipt-url")
def get_receipt_url(payment_id: int, db: Session = Depends(get_db)):
    """Return pre-signed S3 URL to download payment receipt PDF."""
    p = db.query(Payment).filter(Payment.id == payment_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Payment not found.")
    url = get_receipt_presigned_url(p.payment_reference)
    if not url:
        raise HTTPException(status_code=404, detail="Receipt not found in S3.")
    return {"payment_reference": p.payment_reference, "receipt_url": url}


# ── Refund ────────────────────────────────────────────────────────────────────

@router.post("/payments/{payment_id}/refund", response_model=PaymentResponse)
async def refund_payment(
    payment_id: int,
    data: RefundRequest,
    patient_email: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    payment = db.query(Payment).filter(Payment.id == payment_id).first()
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found.")
    if payment.status != PaymentStatus.paid:
        raise HTTPException(status_code=400, detail="Only paid payments can be refunded.")
    if payment.is_refunded:
        raise HTTPException(status_code=400, detail="Payment already refunded.")
    if data.refund_amount > payment.amount:
        raise HTTPException(status_code=400, detail="Refund amount exceeds payment amount.")

    payment.is_refunded   = True
    payment.refund_amount = data.refund_amount
    payment.refund_reason = data.refund_reason
    payment.status        = PaymentStatus.refunded

    invoice = db.query(Invoice).filter(Invoice.id == payment.invoice_id).first()
    if invoice:
        invoice.status = PaymentStatus.refunded

    db.commit()
    db.refresh(payment)

    # CloudWatch
    publish_refund(data.refund_amount)

    # RabbitMQ
    await publish_event("payment.refunded", {
        "payment_id":    payment.id,
        "patient_id":    payment.patient_id,
        "refund_amount": data.refund_amount,
        "reason":        data.refund_reason,
    })

    # SES refund email
    patient_name = invoice.patient_name if invoice else "Patient"
    if patient_email:
        send_refund_confirmation(
            to_email=patient_email,
            patient_name=patient_name,
            payment_reference=payment.payment_reference,
            refund_amount=data.refund_amount,
            refund_reason=data.refund_reason,
        )

    return payment


# ── Patient Payment Summary ───────────────────────────────────────────────────

@router.get("/summary/by-patient/{patient_id}")
def patient_summary(patient_id: int, db: Session = Depends(get_db)):
    invoices = db.query(Invoice).filter(Invoice.patient_id == patient_id).all()
    payments = db.query(Payment).filter(Payment.patient_id == patient_id).all()

    inv_amounts = np.array([i.total_amount for i in invoices]) if invoices else np.array([])
    pay_amounts = np.array([p.amount for p in payments if p.status == PaymentStatus.paid]) \
                  if payments else np.array([])

    # Publish pending invoices metric
    pending_count = sum(1 for i in invoices if i.status == PaymentStatus.pending)
    pending_value = float(np.sum([i.total_amount for i in invoices
                                  if i.status == PaymentStatus.pending]))
    publish_pending_invoices(pending_count, pending_value)

    return {
        "patient_id":     patient_id,
        "total_invoices": len(invoices),
        "total_billed":   round(float(np.sum(inv_amounts)), 2),
        "total_paid":     round(float(np.sum(pay_amounts)), 2),
        "total_pending":  round(pending_value, 2),
        "total_refunded": round(float(np.sum([p.refund_amount for p in payments
                                              if p.is_refunded])), 2),
        "avg_invoice":    round(float(np.mean(inv_amounts)), 2) if len(inv_amounts) else 0.0,
    }


# ── Pandas Billing Export → S3 ────────────────────────────────────────────────

@router.get("/export/billing-csv")
def export_billing_csv(
    department: Optional[str] = Query(None),
    month:      Optional[int] = Query(None, ge=1, le=12),
    year:       Optional[int] = Query(None),
    upload_s3:  bool = Query(True, description="Upload CSV to AWS S3"),
    db: Session = Depends(get_db),
):
    """
    Export billing data as CSV using Pandas.
    Optionally uploads to S3 and returns presigned URL.
    """
    query = db.query(Invoice)
    if department:
        query = query.filter(Invoice.department == department)
    if month and year:
        query = query.filter(
            Invoice.created_at.between(
                f"{year}-{month:02d}-01",
                f"{year}-{month:02d}-31",
            )
        )

    invoices = query.all()
    if not invoices:
        raise HTTPException(status_code=404, detail="No invoices match filters.")

    records = [
        {
            "Invoice Number":   inv.invoice_number,
            "Patient ID":       inv.patient_id,
            "Patient Name":     inv.patient_name,
            "Doctor":           inv.doctor_name,
            "Department":       inv.department,
            "Consultation Fee": inv.consultation_fee,
            "Lab Fee":          inv.lab_fee,
            "Medication Fee":   inv.medication_fee,
            "Other Fee":        inv.other_fee,
            "Discount":         inv.discount,
            "Tax %":            inv.tax_percent,
            "Total Amount":     inv.total_amount,
            "Status":           inv.status,
            "Created At":       inv.created_at.strftime("%Y-%m-%d"),
        }
        for inv in invoices
    ]

    df = pd.DataFrame(records)

    # Pandas summary row
    numeric_cols = ["Consultation Fee", "Lab Fee", "Medication Fee",
                    "Other Fee", "Discount", "Total Amount"]
    summary = {col: round(df[col].sum(), 2) for col in numeric_cols}
    summary["Invoice Number"] = "TOTAL"
    summary["Status"]         = f"{len(df)} invoices"
    df = pd.concat([df, pd.DataFrame([summary])], ignore_index=True)

    csv_bytes = df.to_csv(index=False).encode("utf-8")
    filename  = f"billing-{department or 'all'}-{date.today()}.csv"

    if upload_s3:
        s3_url = upload_billing_export(csv_bytes, filename)
        return {
            "message":  "Billing export uploaded to S3.",
            "s3_url":   s3_url,
            "filename": filename,
            "rows":     len(df) - 1,   # exclude summary row
        }

    # Direct download fallback
    return StreamingResponse(
        io.BytesIO(csv_bytes),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
