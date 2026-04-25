"""
app/services/aws/aws_services.py — Report Service
Full AWS integration:
  - S3:          Store generated CSV/Excel reports
  - Lambda:      Trigger scheduled report generation
  - CloudWatch:  Publish custom HMS operational metrics
"""

import io
import json
import logging
from datetime import date, datetime

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.config import settings

logger = logging.getLogger(__name__)

# ── S3 ────────────────────────────────────────────────────────────────────────

def _s3():
    return boto3.client(
        "s3",
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


def upload_report(data: bytes, filename: str, content_type: str = "text/csv") -> str | None:
    """
    Upload a generated report to S3.
    Key pattern: reports/{year}/{month}/{filename}
    """
    today  = date.today()
    s3_key = f"reports/{today.year}/{today.month:02d}/{filename}"
    try:
        _s3().put_object(
            Bucket=settings.AWS_S3_BUCKET,
            Key=s3_key,
            Body=data,
            ContentType=content_type,
            Metadata={
                "generated_at": datetime.utcnow().isoformat(),
                "service":      "hms-report-service",
            },
        )
        url = (
            f"https://{settings.AWS_S3_BUCKET}.s3."
            f"{settings.AWS_REGION}.amazonaws.com/{s3_key}"
        )
        logger.info("Report uploaded to S3: %s", s3_key)
        return url
    except (BotoCoreError, ClientError) as exc:
        logger.error("S3 upload failed (%s): %s", filename, exc)
        return None


def list_reports(prefix: str = "reports/") -> list[dict]:
    """List all reports stored in S3 under the given prefix."""
    try:
        resp = _s3().list_objects_v2(Bucket=settings.AWS_S3_BUCKET, Prefix=prefix)
        return [
            {
                "key":           obj["Key"],
                "filename":      obj["Key"].split("/")[-1],
                "size_kb":       round(obj["Size"] / 1024, 2),
                "last_modified": obj["LastModified"].isoformat(),
            }
            for obj in resp.get("Contents", [])
        ]
    except (BotoCoreError, ClientError) as exc:
        logger.error("S3 list failed: %s", exc)
        return []


def generate_presigned_url(s3_key: str, expiry: int = 3600) -> str | None:
    """Generate a pre-signed download URL for a report."""
    try:
        return _s3().generate_presigned_url(
            "get_object",
            Params={"Bucket": settings.AWS_S3_BUCKET, "Key": s3_key},
            ExpiresIn=expiry,
        )
    except (BotoCoreError, ClientError) as exc:
        logger.error("Presigned URL failed: %s", exc)
        return None


# ── Lambda ────────────────────────────────────────────────────────────────────

def _lambda():
    return boto3.client(
        "lambda",
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


def trigger_report_lambda(
    report_type: str,
    s3_key: str,
    recipients: list[str] = None,
    invocation_type: str = "Event",         # async fire-and-forget
) -> dict | None:
    """
    Invoke the HMS report Lambda function.
    Lambda handles:
      - Sending the report link via email (SES)
      - Archiving old reports
      - Triggering downstream processing pipelines

    Args:
        report_type:     e.g. 'department', 'payments', 'staff-workload'
        s3_key:          S3 object key of the generated report
        recipients:      List of email addresses to notify
        invocation_type: 'Event' = async, 'RequestResponse' = sync
    """
    payload = {
        "report_type":   report_type,
        "s3_key":        s3_key,
        "s3_bucket":     settings.AWS_S3_BUCKET,
        "generated_at":  datetime.utcnow().isoformat(),
        "recipients":    recipients or [],
    }
    try:
        resp = _lambda().invoke(
            FunctionName=settings.AWS_LAMBDA_FUNCTION,
            InvocationType=invocation_type,
            Payload=json.dumps(payload).encode("utf-8"),
        )
        result = {"status_code": resp.get("StatusCode"), "function": settings.AWS_LAMBDA_FUNCTION}
        if invocation_type == "RequestResponse" and "Payload" in resp:
            result["response"] = json.loads(resp["Payload"].read())
        logger.info("Lambda invoked: %s → %s", settings.AWS_LAMBDA_FUNCTION, report_type)
        return result
    except (BotoCoreError, ClientError) as exc:
        logger.error("Lambda invocation failed: %s", exc)
        return None


# ── CloudWatch ────────────────────────────────────────────────────────────────

NAMESPACE = "HMS/ReportService"


def _cloudwatch():
    return boto3.client(
        "cloudwatch",
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


def _put_metric(name: str, value: float, unit: str = "Count",
                dimensions: list[dict] = None) -> bool:
    metric = {
        "MetricName": name,
        "Value":      value,
        "Unit":       unit,
        "Timestamp":  datetime.utcnow(),
    }
    if dimensions:
        metric["Dimensions"] = dimensions
    try:
        _cloudwatch().put_metric_data(Namespace=NAMESPACE, MetricData=[metric])
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("CloudWatch metric failed (%s): %s", name, exc)
        return False


def publish_admission_metrics(total: int, critical: int, discharged: int):
    """Publish patient admission metrics to CloudWatch."""
    _put_metric("TotalPatients",    total)
    _put_metric("CriticalPatients", critical)
    _put_metric("DischargedToday",  discharged)


def publish_revenue_metrics(total_billed: float, total_collected: float,
                             collection_rate: float):
    """Publish payment revenue metrics to CloudWatch."""
    _put_metric("TotalBilled",      total_billed,      unit="None")
    _put_metric("TotalCollected",   total_collected,   unit="None")
    _put_metric("CollectionRate",   collection_rate,   unit="Percent")


def publish_appointment_metrics(total: int, cancel_rate: float):
    """Publish appointment metrics to CloudWatch."""
    _put_metric("TotalAppointments",   total)
    _put_metric("CancellationRate",    cancel_rate, unit="Percent")


def publish_report_generated(report_type: str, row_count: int, size_kb: float):
    """Track report generation events in CloudWatch."""
    _put_metric(
        "ReportsGenerated", 1,
        dimensions=[{"Name": "ReportType", "Value": report_type}]
    )
    _put_metric(
        "ReportRowCount", row_count,
        dimensions=[{"Name": "ReportType", "Value": report_type}]
    )
