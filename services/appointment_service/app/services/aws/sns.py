"""
app/services/aws/sns.py — Appointment Service
AWS SNS for appointment reminder notifications.
  - SMS reminders 24h before appointment
  - Cancellation notifications
  - Emergency appointment alerts
"""

import json
import logging
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from app.config import settings

logger = logging.getLogger(__name__)


def _client():
    return boto3.client(
        "sns",
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


def send_appointment_reminder(
    phone: str,
    patient_name: str,
    doctor_name: str,
    appointment_date: str,
    appointment_time: str,
    department: str,
    token_number: int,
) -> bool:
    """Send SMS appointment reminder via SNS."""
    message = (
        f"[HMS] Reminder: {patient_name}, your appointment with "
        f"{doctor_name} ({department}) is on {appointment_date} at {appointment_time}. "
        f"Token #{token_number}. Presbyterian Health Care Services."
    )
    try:
        _client().publish(
            PhoneNumber=phone,
            Message=message,
            MessageAttributes={
                "AWS.SNS.SMS.SenderID":  {"DataType": "String", "StringValue": "HMS"},
                "AWS.SNS.SMS.SMSType":   {"DataType": "String", "StringValue": "Transactional"},
            },
        )
        logger.info("SNS reminder sent to %s for appt on %s", phone, appointment_date)
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("SNS reminder failed: %s", exc)
        return False


def send_cancellation_sms(
    phone: str,
    patient_name: str,
    appointment_date: str,
    doctor_name: str,
    reason: str = "",
) -> bool:
    """Notify patient of appointment cancellation via SNS SMS."""
    message = (
        f"[HMS] Your appointment with {doctor_name} on {appointment_date} "
        f"has been cancelled. {('Reason: ' + reason) if reason else ''} "
        f"Please call us to reschedule. Presbyterian HMS."
    )
    try:
        _client().publish(
            PhoneNumber=phone,
            Message=message,
            MessageAttributes={
                "AWS.SNS.SMS.SenderID": {"DataType": "String", "StringValue": "HMS"},
                "AWS.SNS.SMS.SMSType":  {"DataType": "String", "StringValue": "Transactional"},
            },
        )
        logger.info("SNS cancellation SMS sent to %s", phone)
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("SNS cancellation SMS failed: %s", exc)
        return False


def publish_appointment_event(topic_arn: str, event_type: str, payload: dict) -> bool:
    """Publish appointment event to SNS topic (for SQS subscribers)."""
    try:
        _client().publish(
            TopicArn=topic_arn,
            Subject=event_type,
            Message=json.dumps(payload),
        )
        logger.info("SNS topic event published: %s", event_type)
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("SNS topic publish failed (%s): %s", event_type, exc)
        return False
