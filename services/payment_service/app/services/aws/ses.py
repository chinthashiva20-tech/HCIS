"""
app/services/aws/ses.py — Payment Service
AWS SES for transactional payment emails:
  - Invoice generated notification
  - Payment receipt confirmation
  - Refund confirmation
"""

import logging
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from app.config import settings

logger = logging.getLogger(__name__)


def _client():
    return boto3.client(
        "ses",
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


def send_invoice_email(
    to_email: str,
    patient_name: str,
    invoice_number: str,
    department: str,
    doctor_name: str,
    consultation_fee: float,
    lab_fee: float,
    medication_fee: float,
    other_fee: float,
    discount: float,
    tax_percent: float,
    total_amount: float,
) -> bool:
    """Send a formatted invoice email to the patient."""
    subject = f"Invoice {invoice_number} — Presbyterian Health Care Services"

    subtotal = consultation_fee + lab_fee + medication_fee + other_fee - discount
    tax_amt  = round(subtotal * tax_percent / 100, 2)

    html_body = f"""
    <html>
    <body style="font-family:Arial,sans-serif;color:#333;max-width:600px;margin:auto;">
        <div style="background:#1A56A0;padding:20px;color:white;text-align:center;">
            <h2 style="margin:0;">Presbyterian Health Care Services</h2>
            <p style="margin:4px 0;font-size:13px;">Tax Invoice</p>
        </div>
        <div style="padding:24px;">
            <table style="width:100%;margin-bottom:16px;">
                <tr>
                    <td><strong>Invoice #:</strong> {invoice_number}</td>
                    <td style="text-align:right;"><strong>Patient:</strong> {patient_name}</td>
                </tr>
                <tr>
                    <td><strong>Department:</strong> {department}</td>
                    <td style="text-align:right;"><strong>Doctor:</strong> {doctor_name}</td>
                </tr>
            </table>
            <table style="width:100%;border-collapse:collapse;font-size:14px;">
                <thead>
                    <tr style="background:#f5f5f5;">
                        <th style="padding:8px;text-align:left;">Description</th>
                        <th style="padding:8px;text-align:right;">Amount (₹)</th>
                    </tr>
                </thead>
                <tbody>
                    <tr><td style="padding:8px;">Consultation Fee</td><td style="padding:8px;text-align:right;">{consultation_fee:.2f}</td></tr>
                    <tr><td style="padding:8px;">Lab Tests</td><td style="padding:8px;text-align:right;">{lab_fee:.2f}</td></tr>
                    <tr><td style="padding:8px;">Medication</td><td style="padding:8px;text-align:right;">{medication_fee:.2f}</td></tr>
                    <tr><td style="padding:8px;">Other Charges</td><td style="padding:8px;text-align:right;">{other_fee:.2f}</td></tr>
                    <tr style="color:green;"><td style="padding:8px;">Discount</td><td style="padding:8px;text-align:right;">-{discount:.2f}</td></tr>
                    <tr style="border-top:1px solid #ddd;"><td style="padding:8px;">Subtotal</td><td style="padding:8px;text-align:right;">{subtotal:.2f}</td></tr>
                    <tr><td style="padding:8px;">GST ({tax_percent}%)</td><td style="padding:8px;text-align:right;">{tax_amt:.2f}</td></tr>
                    <tr style="background:#1A56A0;color:white;font-weight:bold;">
                        <td style="padding:10px;">Total Amount</td>
                        <td style="padding:10px;text-align:right;">₹{total_amount:.2f}</td>
                    </tr>
                </tbody>
            </table>
            <p style="margin-top:20px;font-size:12px;color:#888;">
                This is a system-generated invoice. Please retain for your records.
            </p>
        </div>
    </body>
    </html>
    """
    try:
        _client().send_email(
            Source=settings.AWS_SES_SENDER,
            Destination={"ToAddresses": [to_email]},
            Message={
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body":    {"Html": {"Data": html_body, "Charset": "UTF-8"}},
            },
        )
        logger.info("SES invoice email sent to %s: %s", to_email, invoice_number)
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("SES invoice email failed (%s): %s", invoice_number, exc)
        return False


def send_payment_receipt(
    to_email: str,
    patient_name: str,
    invoice_number: str,
    payment_reference: str,
    amount: float,
    method: str,
    transaction_id: str,
    paid_at: str,
) -> bool:
    """Send payment receipt confirmation email."""
    subject   = f"Payment Receipt — {payment_reference}"
    html_body = f"""
    <html>
    <body style="font-family:Arial,sans-serif;color:#333;max-width:600px;margin:auto;">
        <div style="background:#1A56A0;padding:20px;color:white;text-align:center;">
            <h2 style="margin:0;">Payment Confirmed ✓</h2>
        </div>
        <div style="padding:24px;">
            <p>Dear {patient_name},</p>
            <p>Your payment has been successfully processed.</p>
            <table style="width:100%;border-collapse:collapse;font-size:14px;margin:16px 0;">
                <tr style="background:#f5f5f5;"><th style="padding:8px;text-align:left;" colspan="2">Payment Details</th></tr>
                <tr><td style="padding:8px;">Payment Reference</td><td style="padding:8px;font-weight:bold;">{payment_reference}</td></tr>
                <tr><td style="padding:8px;">Invoice Number</td><td style="padding:8px;">{invoice_number}</td></tr>
                <tr><td style="padding:8px;">Amount Paid</td><td style="padding:8px;color:green;font-weight:bold;">₹{amount:.2f}</td></tr>
                <tr><td style="padding:8px;">Payment Method</td><td style="padding:8px;">{method.upper()}</td></tr>
                <tr><td style="padding:8px;">Transaction ID</td><td style="padding:8px;">{transaction_id}</td></tr>
                <tr><td style="padding:8px;">Paid At</td><td style="padding:8px;">{paid_at}</td></tr>
            </table>
            <p style="font-size:12px;color:#888;">Thank you for choosing Presbyterian Health Care Services.</p>
        </div>
    </body>
    </html>
    """
    try:
        _client().send_email(
            Source=settings.AWS_SES_SENDER,
            Destination={"ToAddresses": [to_email]},
            Message={
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body":    {"Html": {"Data": html_body, "Charset": "UTF-8"}},
            },
        )
        logger.info("SES receipt sent to %s: %s", to_email, payment_reference)
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("SES receipt failed (%s): %s", payment_reference, exc)
        return False


def send_refund_confirmation(
    to_email: str,
    patient_name: str,
    payment_reference: str,
    refund_amount: float,
    refund_reason: str,
) -> bool:
    """Send refund confirmation email."""
    subject   = f"Refund Processed — {payment_reference}"
    html_body = f"""
    <html>
    <body style="font-family:Arial,sans-serif;color:#333;max-width:600px;margin:auto;">
        <div style="background:#639922;padding:20px;color:white;text-align:center;">
            <h2 style="margin:0;">Refund Processed</h2>
        </div>
        <div style="padding:24px;">
            <p>Dear {patient_name},</p>
            <p>A refund of <strong>₹{refund_amount:.2f}</strong> has been processed
               for payment <strong>{payment_reference}</strong>.</p>
            <p><strong>Reason:</strong> {refund_reason}</p>
            <p>Refunds typically reflect in your account within 5–7 business days.</p>
            <p style="font-size:12px;color:#888;">Presbyterian Health Care Services</p>
        </div>
    </body>
    </html>
    """
    try:
        _client().send_email(
            Source=settings.AWS_SES_SENDER,
            Destination={"ToAddresses": [to_email]},
            Message={
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body":    {"Html": {"Data": html_body, "Charset": "UTF-8"}},
            },
        )
        logger.info("SES refund email sent to %s", to_email)
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("SES refund email failed: %s", exc)
        return False
