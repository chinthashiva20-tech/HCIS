"""
utils/aws/s3.py  — Patient Service
AWS S3 helper for patient document storage.

Used for:
  - Uploading patient discharge summary PDFs
  - Storing scanned medical documents
  - Generating pre-signed download URLs
"""

import logging
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings

logger = logging.getLogger(__name__)


def _client():
    return boto3.client(
        "s3",
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


def upload_patient_document(
    file_bytes: bytes,
    patient_id: str,
    filename: str,
    content_type: str = "application/pdf",
) -> str | None:
    """
    Upload a patient document to S3.
    Key pattern: patients/{patient_id}/documents/{filename}

    Returns S3 URL or None on failure.
    """
    s3_key = f"patients/{patient_id}/documents/{filename}"
    try:
        _client().put_object(
            Bucket=settings.AWS_S3_BUCKET,
            Key=s3_key,
            Body=file_bytes,
            ContentType=content_type,
            ServerSideEncryption="AES256",      # encrypt at rest
            Metadata={"patient_id": patient_id},
        )
        url = (
            f"https://{settings.AWS_S3_BUCKET}.s3."
            f"{settings.AWS_REGION}.amazonaws.com/{s3_key}"
        )
        logger.info("Uploaded patient document: %s", s3_key)
        return url
    except (BotoCoreError, ClientError) as exc:
        logger.error("S3 upload failed for patient %s: %s", patient_id, exc)
        return None


def generate_presigned_url(patient_id: str, filename: str, expiry: int = 3600) -> str | None:
    """
    Generate a time-limited pre-signed URL for a patient document.
    Default expiry: 1 hour.
    """
    s3_key = f"patients/{patient_id}/documents/{filename}"
    try:
        url = _client().generate_presigned_url(
            "get_object",
            Params={"Bucket": settings.AWS_S3_BUCKET, "Key": s3_key},
            ExpiresIn=expiry,
        )
        return url
    except (BotoCoreError, ClientError) as exc:
        logger.error("Presigned URL failed for %s: %s", s3_key, exc)
        return None


def list_patient_documents(patient_id: str) -> list[dict]:
    """List all documents stored for a given patient."""
    prefix = f"patients/{patient_id}/documents/"
    try:
        resp = _client().list_objects_v2(
            Bucket=settings.AWS_S3_BUCKET, Prefix=prefix
        )
        return [
            {
                "filename":      obj["Key"].replace(prefix, ""),
                "size_kb":       round(obj["Size"] / 1024, 2),
                "last_modified": obj["LastModified"].isoformat(),
                "key":           obj["Key"],
            }
            for obj in resp.get("Contents", [])
        ]
    except (BotoCoreError, ClientError) as exc:
        logger.error("S3 list failed for patient %s: %s", patient_id, exc)
        return []


def delete_patient_document(patient_id: str, filename: str) -> bool:
    """Delete a specific patient document from S3."""
    s3_key = f"patients/{patient_id}/documents/{filename}"
    try:
        _client().delete_object(Bucket=settings.AWS_S3_BUCKET, Key=s3_key)
        logger.info("Deleted S3 object: %s", s3_key)
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("S3 delete failed for %s: %s", s3_key, exc)
        return False
