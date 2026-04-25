"""
utils/aws/sns.py  — Patient Service
AWS SNS for critical patient status notifications.

Used for:
  - Alerting emergency contact when patient becomes critical
  - Notifying assigned doctor of status changes
  - Broadcasting department-level alerts
"""

import json
import logging
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings

logger = logging.getLogger(__name__)


def _client():
    return boto3.client(
        "sns",
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


def publish_critical_alert(patient_id: str, patient_name: str, ward: str, phone: str) -> bool:
    """
    Publish an SMS alert via SNS when a patient is marked critical.
    Uses SNS direct publish to a phone number (E.164 format).

    Args:
        patient_id:   Patient ID e.g. P00001
        patient_name: Full name
        ward:         Ward/department
        phone:        Emergency contact phone in E.164 format e.g. +919876543210

    Returns True if published successfully.
    """
    message = (
        f"[HMS ALERT] Patient {patient_name} ({patient_id}) in {ward} "
        f"has been marked CRITICAL. Please contact the hospital immediately."
    )
    try:
        _client().publish(
            PhoneNumber=phone,
            Message=message,
            MessageAttributes={
                "AWS.SNS.SMS.SenderID": {
                    "DataType": "String",
                    "StringValue": "HMS",
                },
                "AWS.SNS.SMS.SMSType": {
                    "DataType": "String",
                    "StringValue": "Transactional",
                },
            },
        )
        logger.info("SNS critical alert sent for patient %s to %s", patient_id, phone)
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("SNS publish failed for patient %s: %s", patient_id, exc)
        return False


def publish_to_topic(topic_arn: str, subject: str, payload: dict) -> bool:
    """
    Publish a structured event to an SNS topic.
    Other services (Lambda, SQS) can subscribe to receive these events.

    Args:
        topic_arn: ARN of the SNS topic
        subject:   Message subject
        payload:   Dict payload (will be JSON-encoded)
    """
    try:
        _client().publish(
            TopicArn=topic_arn,
            Subject=subject,
            Message=json.dumps(payload),
            MessageStructure="string",
        )
        logger.info("Published to SNS topic %s: %s", topic_arn, subject)
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("SNS topic publish failed (%s): %s", topic_arn, exc)
        return False


def publish_discharge_notification(
    topic_arn: str, patient_id: str, patient_name: str, ward: str
) -> bool:
    """Notify department staff when a patient is discharged."""
    return publish_to_topic(
        topic_arn=topic_arn,
        subject=f"Patient Discharged: {patient_name}",
        payload={
            "event":        "patient.discharged",
            "patient_id":   patient_id,
            "patient_name": patient_name,
            "ward":         ward,
        },
    )
