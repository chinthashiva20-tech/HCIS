import logging
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from app.config import settings

logger = logging.getLogger(__name__)


def upload_to_s3(data: bytes, s3_key: str, content_type: str = "text/csv") -> str | None:
    try:
        client = boto3.client(
            "s3",
            region_name=settings.AWS_REGION,
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        )
        client.put_object(
            Bucket=settings.AWS_S3_BUCKET,
            Key=s3_key,
            Body=data,
            ContentType=content_type,
        )
        url = (f"https://{settings.AWS_S3_BUCKET}.s3."
               f"{settings.AWS_REGION}.amazonaws.com/{s3_key}")
        logger.info("Uploaded to S3: %s", url)
        return url
    except (BotoCoreError, ClientError) as exc:
        logger.error("S3 upload failed: %s", exc)
        return None
