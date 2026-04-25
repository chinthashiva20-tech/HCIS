"""
utils/aws/cloudwatch.py — Staff Service
Publishes custom CloudWatch metrics for shift coverage and staffing levels.
These metrics feed into CloudWatch dashboards and alarms.
"""

import logging
from datetime import datetime
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings

logger = logging.getLogger(__name__)

NAMESPACE = "HMS/StaffService"


def _client():
    return boto3.client(
        "cloudwatch",
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


def put_metric(metric_name: str, value: float, unit: str = "Count",
               dimensions: list[dict] = None) -> bool:
    """
    Publish a single custom metric to CloudWatch.

    Args:
        metric_name: e.g. 'StaffOnDuty', 'DoctorsOnDuty', 'ShiftCoverage'
        value:       Numeric value
        unit:        CloudWatch unit string ('Count', 'Percent', etc.)
        dimensions:  List of {Name, Value} dicts for filtering in dashboards
    """
    metric_data = {
        "MetricName": metric_name,
        "Value":      value,
        "Unit":       unit,
        "Timestamp":  datetime.utcnow(),
    }
    if dimensions:
        metric_data["Dimensions"] = dimensions

    try:
        _client().put_metric_data(
            Namespace=NAMESPACE,
            MetricData=[metric_data],
        )
        logger.info("CloudWatch metric published: %s = %s", metric_name, value)
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("CloudWatch metric failed (%s): %s", metric_name, exc)
        return False


def publish_shift_coverage(department: str, on_duty_count: int, total_staff: int) -> bool:
    """
    Publish shift coverage percentage for a department.
    Used to trigger CloudWatch alarms when coverage drops below threshold.
    """
    coverage_pct = (on_duty_count / total_staff * 100) if total_staff > 0 else 0.0
    return put_metric(
        metric_name="ShiftCoveragePercent",
        value=round(coverage_pct, 2),
        unit="Percent",
        dimensions=[{"Name": "Department", "Value": department}],
    )


def publish_staff_on_duty(total_on_duty: int, doctors: int, nurses: int) -> bool:
    """Publish overall on-duty staffing counts as CloudWatch metrics."""
    success = True
    for name, val in [
        ("TotalStaffOnDuty", total_on_duty),
        ("DoctorsOnDuty",    doctors),
        ("NursesOnDuty",     nurses),
    ]:
        if not put_metric(name, val):
            success = False
    return success


def publish_leave_count(department: str, leave_count: int) -> bool:
    """Track how many staff are on leave per department."""
    return put_metric(
        metric_name="StaffOnLeave",
        value=leave_count,
        unit="Count",
        dimensions=[{"Name": "Department", "Value": department}],
    )
