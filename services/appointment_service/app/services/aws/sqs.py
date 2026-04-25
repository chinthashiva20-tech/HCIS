"""
app/services/aws/sqs.py — Appointment Service
AWS SQS dead-letter queue (DLQ) for failed booking events.
When a booking fails after all retries, the event is sent to SQS
for manual review and reprocessing.
"""

import json
import logging
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from app.config import settings

logger = logging.getLogger(__name__)


def _client():
    return boto3.client(
        "sqs",
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


def send_to_dlq(payload: dict, failure_reason: str) -> bool:
    """
    Send a failed booking event to the SQS Dead Letter Queue.
    Used when:
      - RabbitMQ publish fails after all retries
      - DB write fails after Redis lock acquired
      - Payment service unreachable for invoice creation

    Args:
        payload:        Original booking payload dict
        failure_reason: Human-readable failure description
    """
    if not settings.AWS_SQS_DLQ_URL:
        logger.warning("SQS DLQ URL not configured. Skipping DLQ send.")
        return False

    message = {
        "failed_payload":  payload,
        "failure_reason":  failure_reason,
        "service":         "appointment_service",
        "retry_count":     payload.get("retry_count", 0),
    }
    try:
        _client().send_message(
            QueueUrl=settings.AWS_SQS_DLQ_URL,
            MessageBody=json.dumps(message),
            MessageAttributes={
                "ServiceName": {
                    "DataType":    "String",
                    "StringValue": "appointment_service",
                },
                "FailureReason": {
                    "DataType":    "String",
                    "StringValue": failure_reason[:256],
                },
            },
        )
        logger.info("Failed event sent to SQS DLQ: %s", failure_reason)
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("SQS DLQ send failed: %s", exc)
        return False


def receive_dlq_messages(max_messages: int = 10) -> list[dict]:
    """
    Poll SQS DLQ for failed booking events (admin/ops tool).
    Returns list of failed event payloads for manual review.
    """
    if not settings.AWS_SQS_DLQ_URL:
        return []
    try:
        resp = _client().receive_message(
            QueueUrl=settings.AWS_SQS_DLQ_URL,
            MaxNumberOfMessages=min(max_messages, 10),
            WaitTimeSeconds=5,
        )
        messages = []
        for msg in resp.get("Messages", []):
            body = json.loads(msg["Body"])
            messages.append({
                "message_id":    msg["MessageId"],
                "receipt_handle":msg["ReceiptHandle"],
                "body":          body,
            })
        return messages
    except (BotoCoreError, ClientError) as exc:
        logger.error("SQS DLQ receive failed: %s", exc)
        return []


def delete_dlq_message(receipt_handle: str) -> bool:
    """Delete a processed DLQ message (after manual reprocessing)."""
    if not settings.AWS_SQS_DLQ_URL:
        return False
    try:
        _client().delete_message(
            QueueUrl=settings.AWS_SQS_DLQ_URL,
            ReceiptHandle=receipt_handle,
        )
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("SQS delete failed: %s", exc)
        return False
