"""
app/services/aws/s3.py — Payment Service
S3 storage for payment receipts and billing exports.
"""

import logging
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from app.config import settings

logger = logging.getLogger(__name__)


def _client():
    return boto3.client(
        "s3",
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


def upload_receipt(receipt_bytes: bytes, payment_reference: str) -> str | None:
    """
    Upload a payment receipt to S3.
    Key: payments/receipts/{payment_reference}.pdf
    """
    s3_key = f"payments/receipts/{payment_reference}.pdf"
    try:
        _client().put_object(
            Bucket=settings.AWS_S3_BUCKET,
            Key=s3_key,
            Body=receipt_bytes,
            ContentType="application/pdf",
            ServerSideEncryption="AES256",
        )
        url = (
            f"https://{settings.AWS_S3_BUCKET}.s3."
            f"{settings.AWS_REGION}.amazonaws.com/{s3_key}"
        )
        logger.info("Receipt uploaded: %s", s3_key)
        return url
    except (BotoCoreError, ClientError) as exc:
        logger.error("S3 receipt upload failed (%s): %s", payment_reference, exc)
        return None


def upload_billing_export(csv_bytes: bytes, filename: str) -> str | None:
    """Upload a billing CSV export to S3."""
    s3_key = f"payments/exports/{filename}"
    try:
        _client().put_object(
            Bucket=settings.AWS_S3_BUCKET,
            Key=s3_key,
            Body=csv_bytes,
            ContentType="text/csv",
        )
        return (
            f"https://{settings.AWS_S3_BUCKET}.s3."
            f"{settings.AWS_REGION}.amazonaws.com/{s3_key}"
        )
    except (BotoCoreError, ClientError) as exc:
        logger.error("S3 billing export failed: %s", exc)
        return None


def get_receipt_presigned_url(payment_reference: str, expiry: int = 3600) -> str | None:
    """Generate pre-signed URL for receipt download."""
    s3_key = f"payments/receipts/{payment_reference}.pdf"
    try:
        return _client().generate_presigned_url(
            "get_object",
            Params={"Bucket": settings.AWS_S3_BUCKET, "Key": s3_key},
            ExpiresIn=expiry,
        )
    except (BotoCoreError, ClientError) as exc:
        logger.error("Presigned URL failed (%s): %s", payment_reference, exc)
        return None
