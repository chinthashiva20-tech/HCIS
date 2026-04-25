"""
app/services/aws/cloudwatch.py — Payment Service
CloudWatch custom metrics for revenue tracking.
"""

import logging
from datetime import datetime
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from app.config import settings

logger    = logging.getLogger(__name__)
NAMESPACE = "HMS/PaymentService"


def _client():
    return boto3.client(
        "cloudwatch",
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


def _put(name: str, value: float, unit: str = "Count",
         dimensions: list[dict] = None) -> bool:
    metric = {"MetricName": name, "Value": value, "Unit": unit,
               "Timestamp": datetime.utcnow()}
    if dimensions:
        metric["Dimensions"] = dimensions
    try:
        _client().put_metric_data(Namespace=NAMESPACE, MetricData=[metric])
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("CloudWatch metric failed (%s): %s", name, exc)
        return False


def publish_payment_made(amount: float, method: str, department: str):
    """Publish a payment event to CloudWatch."""
    _put("PaymentCount",  1,      dimensions=[{"Name": "Method",     "Value": method}])
    _put("PaymentAmount", amount, unit="None",
         dimensions=[{"Name": "Department", "Value": department}])


def publish_invoice_created(total_amount: float, department: str):
    """Track new invoice creation."""
    _put("InvoiceCreated", 1, dimensions=[{"Name": "Department", "Value": department}])
    _put("InvoiceAmount",  total_amount, unit="None",
         dimensions=[{"Name": "Department", "Value": department}])


def publish_refund(refund_amount: float):
    """Track refund events."""
    _put("RefundCount",  1)
    _put("RefundAmount", refund_amount, unit="None")


def publish_pending_invoices(count: int, total_value: float):
    """Track outstanding (unpaid) invoice metrics for billing alerts."""
    _put("PendingInvoiceCount", count)
    _put("PendingInvoiceValue", total_value, unit="None")
