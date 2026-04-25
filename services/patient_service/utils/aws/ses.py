"""
utils/aws/ses.py  — Patient Service
AWS SES for transactional emails.

Used for:
  - Sending discharge summaries to patients
  - Appointment confirmation emails
  - Test result notifications
"""

import logging
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings

logger = logging.getLogger(__name__)


def _client():
    return boto3.client(
        "ses",
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


def send_discharge_summary(
    to_email: str,
    patient_name: str,
    patient_id: str,
    ward: str,
    doctor_name: str,
    admitted_at: str,
    discharged_at: str,
    diagnosis: str,
    prescription: str = "",
) -> bool:
    """
    Send a discharge summary email to the patient via AWS SES.

    Args:
        to_email:      Patient's email address
        patient_name:  Full name
        patient_id:    HMS patient ID
        ward:          Ward/department
        doctor_name:   Treating doctor
        admitted_at:   Admission datetime string
        discharged_at: Discharge datetime string
        diagnosis:     Final diagnosis
        prescription:  Discharge prescription (optional)

    Returns True if email sent successfully.
    """
    subject = f"Discharge Summary — {patient_name} ({patient_id})"

    html_body = f"""
    <html>
    <body style="font-family: Arial, sans-serif; color: #333;">
        <h2 style="color: #1A56A0;">Presbyterian Health Care Services</h2>
        <h3>Patient Discharge Summary</h3>
        <hr/>
        <table style="width:100%; border-collapse: collapse;">
            <tr><td><strong>Patient Name</strong></td><td>{patient_name}</td></tr>
            <tr><td><strong>Patient ID</strong></td><td>{patient_id}</td></tr>
            <tr><td><strong>Ward</strong></td><td>{ward}</td></tr>
            <tr><td><strong>Treating Doctor</strong></td><td>{doctor_name}</td></tr>
            <tr><td><strong>Admitted On</strong></td><td>{admitted_at}</td></tr>
            <tr><td><strong>Discharged On</strong></td><td>{discharged_at}</td></tr>
            <tr><td><strong>Diagnosis</strong></td><td>{diagnosis}</td></tr>
            <tr><td><strong>Prescription</strong></td><td>{prescription or 'N/A'}</td></tr>
        </table>
        <hr/>
        <p style="font-size:12px; color:#888;">
            This is an automated message from Presbyterian HMS.
            Please retain this for your records.
        </p>
    </body>
    </html>
    """

    text_body = (
        f"DISCHARGE SUMMARY\n"
        f"Patient: {patient_name} ({patient_id})\n"
        f"Ward: {ward}\n"
        f"Doctor: {doctor_name}\n"
        f"Admitted: {admitted_at}\n"
        f"Discharged: {discharged_at}\n"
        f"Diagnosis: {diagnosis}\n"
        f"Prescription: {prescription or 'N/A'}\n"
    )

    try:
        _client().send_email(
            Source=settings.AWS_SES_SENDER,
            Destination={"ToAddresses": [to_email]},
            Message={
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body": {
                    "Html": {"Data": html_body, "Charset": "UTF-8"},
                    "Text": {"Data": text_body, "Charset": "UTF-8"},
                },
            },
        )
        logger.info("SES discharge email sent to %s for patient %s", to_email, patient_id)
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("SES send failed for patient %s: %s", patient_id, exc)
        return False


def send_admission_confirmation(
    to_email: str,
    patient_name: str,
    patient_id: str,
    ward: str,
    bed_number: str,
) -> bool:
    """Send admission confirmation email to patient."""
    subject = f"Admission Confirmed — {patient_name}"
    html_body = f"""
    <html><body style="font-family: Arial, sans-serif;">
        <h2 style="color: #1A56A0;">Presbyterian Health Care Services</h2>
        <p>Dear {patient_name},</p>
        <p>Your admission has been confirmed.</p>
        <ul>
            <li><strong>Patient ID:</strong> {patient_id}</li>
            <li><strong>Ward:</strong> {ward}</li>
            <li><strong>Bed:</strong> {bed_number or 'To be assigned'}</li>
        </ul>
        <p>Please keep your Patient ID safe for all future references.</p>
    </body></html>
    """
    try:
        _client().send_email(
            Source=settings.AWS_SES_SENDER,
            Destination={"ToAddresses": [to_email]},
            Message={
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body": {"Html": {"Data": html_body, "Charset": "UTF-8"}},
            },
        )
        logger.info("SES admission email sent to %s", to_email)
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("SES admission email failed: %s", exc)
        return False
