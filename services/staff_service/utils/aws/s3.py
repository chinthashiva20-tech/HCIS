"""
utils/aws/s3.py — Staff Service
S3 storage for staff profile photos and policy documents.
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


def upload_profile_photo(file_bytes: bytes, employee_id: str, filename: str) -> str | None:
    """
    Upload a staff member's profile photo to S3.
    Key pattern: staff/{employee_id}/photo/{filename}
    """
    s3_key = f"staff/{employee_id}/photo/{filename}"
    try:
        _client().put_object(
            Bucket=settings.AWS_S3_BUCKET,
            Key=s3_key,
            Body=file_bytes,
            ContentType="image/jpeg",
            ACL="public-read",              # profile photos are public
        )
        url = (
            f"https://{settings.AWS_S3_BUCKET}.s3."
            f"{settings.AWS_REGION}.amazonaws.com/{s3_key}"
        )
        logger.info("Uploaded profile photo for %s: %s", employee_id, url)
        return url
    except (BotoCoreError, ClientError) as exc:
        logger.error("S3 photo upload failed for %s: %s", employee_id, exc)
        return None


def get_profile_photo_url(employee_id: str) -> str | None:
    """Return the S3 URL of a staff profile photo if it exists."""
    prefix = f"staff/{employee_id}/photo/"
    try:
        resp = _client().list_objects_v2(
            Bucket=settings.AWS_S3_BUCKET, Prefix=prefix, MaxKeys=1
        )
        objects = resp.get("Contents", [])
        if not objects:
            return None
        key = objects[0]["Key"]
        return (
            f"https://{settings.AWS_S3_BUCKET}.s3."
            f"{settings.AWS_REGION}.amazonaws.com/{key}"
        )
    except (BotoCoreError, ClientError) as exc:
        logger.error("S3 photo fetch failed for %s: %s", employee_id, exc)
        return None


def upload_schedule_export(csv_bytes: bytes, filename: str) -> str | None:
    """Upload a generated schedule export CSV to S3."""
    s3_key = f"staff/exports/schedules/{filename}"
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
        logger.error("S3 schedule export failed: %s", exc)
        return None
