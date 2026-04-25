"""
app/routes/reports.py — Report Service
All report endpoints with AWS S3, Lambda, CloudWatch integration.
"""

from datetime import date
from fastapi import APIRouter, HTTPException, Query
from typing import Optional

from app.services.analytics import (
    department_report, payment_report,
    staff_workload_report, appointment_trend_report,
    correlation_report, to_csv_bytes, to_excel_bytes,
)
from app.services.aws.aws_services import (
    upload_report, list_reports, generate_presigned_url,
    trigger_report_lambda,
    publish_admission_metrics, publish_revenue_metrics,
    publish_appointment_metrics, publish_report_generated,
)

router = APIRouter()


# ── Department Report ─────────────────────────────────────────────────────────

@router.get("/department", summary="Department-wise patient analytics")
async def get_department_report(
    start_date: Optional[date] = Query(None),
    end_date:   Optional[date] = Query(None),
    publish_metrics: bool = Query(True, description="Publish results to CloudWatch"),
):
    data = await department_report(start_date, end_date)
    if "detail" in data:
        raise HTTPException(status_code=404, detail=data["detail"])

    # Publish CloudWatch metrics
    if publish_metrics and "overall" in data:
        ov = data["overall"]
        publish_admission_metrics(
            total=ov.get("total_patients", 0),
            critical=ov.get("total_critical", 0),
            discharged=ov.get("total_discharged", 0),
        )

    return data


# ── Payment Report ────────────────────────────────────────────────────────────

@router.get("/payments", summary="Revenue and payment analytics")
async def get_payment_report(
    start_date: Optional[date] = Query(None),
    end_date:   Optional[date] = Query(None),
    publish_metrics: bool = Query(True),
):
    data = await payment_report(start_date, end_date)
    if "detail" in data:
        raise HTTPException(status_code=404, detail=data["detail"])

    if publish_metrics and "summary" in data:
        s = data["summary"]
        publish_revenue_metrics(
            total_billed=s.get("total_billed", 0),
            total_collected=s.get("total_collected", 0),
            collection_rate=s.get("collection_rate", 0),
        )

    return data


# ── Staff Workload Report ─────────────────────────────────────────────────────

@router.get("/staff-workload", summary="Doctor workload + NumPy overload detection")
async def get_staff_workload():
    data = await staff_workload_report()
    if "detail" in data:
        raise HTTPException(status_code=404, detail=data["detail"])
    return data


# ── Appointment Trends ────────────────────────────────────────────────────────

@router.get("/appointment-trends", summary="Booking trends, peak hours, cancellation rates")
async def get_appointment_trends(
    days: int = Query(30, ge=7, le=365, description="Number of days to analyse"),
    publish_metrics: bool = Query(True),
):
    data = await appointment_trend_report(days=days)
    if "detail" in data:
        raise HTTPException(status_code=404, detail=data["detail"])

    if publish_metrics:
        publish_appointment_metrics(
            total=data.get("total_appointments", 0),
            cancel_rate=data.get("cancellation_rate_pct", 0),
        )

    return data


# ── Correlation Report ────────────────────────────────────────────────────────

@router.get("/correlation", summary="NumPy Pearson correlation: admissions vs revenue")
async def get_correlation():
    data = await correlation_report()
    if "detail" in data:
        raise HTTPException(status_code=404, detail=data["detail"])
    return data


# ── Export to S3 (CSV) ────────────────────────────────────────────────────────

@router.post("/export/csv", summary="Export report as CSV → upload to AWS S3")
async def export_csv(
    report_type: str = Query(
        "department",
        description="department | payments | staff-workload | appointment-trends",
    ),
    start_date:  Optional[date] = Query(None),
    end_date:    Optional[date] = Query(None),
    notify_emails: str = Query("", description="Comma-separated emails to notify via Lambda"),
    trigger_lambda_fn: bool = Query(True, description="Trigger Lambda after upload"),
):
    """
    Generate a report using Pandas, upload CSV to AWS S3,
    optionally trigger Lambda for email delivery.
    Returns S3 URL + pre-signed download link.
    """
    # Generate report
    if report_type == "department":
        data    = await department_report(start_date, end_date)
        csv_key = "by_department"
    elif report_type == "payments":
        data    = await payment_report(start_date, end_date)
        csv_key = "by_department"
    elif report_type == "staff-workload":
        data    = await staff_workload_report()
        csv_key = "doctors"
    elif report_type == "appointment-trends":
        data    = await appointment_trend_report()
        csv_key = "daily_trend"
    else:
        raise HTTPException(status_code=400, detail=f"Unknown report_type: {report_type}")

    if "detail" in data:
        raise HTTPException(status_code=404, detail=data["detail"])

    # Pandas → CSV bytes
    csv_bytes = to_csv_bytes(data, key=csv_key)
    row_count = len(data.get(csv_key, []))

    # Upload to S3
    today    = date.today().isoformat()
    filename = f"{report_type}-{today}.csv"
    s3_url   = upload_report(csv_bytes, filename, content_type="text/csv")

    if not s3_url:
        raise HTTPException(status_code=502, detail="Failed to upload report to S3.")

    # CloudWatch metric
    publish_report_generated(report_type, row_count, len(csv_bytes) / 1024)

    # Extract S3 key from URL for Lambda + presigned URL
    s3_key_path = f"reports/{date.today().year}/{date.today().month:02d}/{filename}"
    presigned   = generate_presigned_url(s3_key_path)

    # Trigger Lambda for async email delivery
    lambda_result = None
    if trigger_lambda_fn:
        recipients = [e.strip() for e in notify_emails.split(",") if e.strip()]
        lambda_result = trigger_report_lambda(
            report_type=report_type,
            s3_key=s3_key_path,
            recipients=recipients,
        )

    return {
        "message":         "Report generated and uploaded to S3.",
        "report_type":     report_type,
        "s3_url":          s3_url,
        "presigned_url":   presigned,
        "filename":        filename,
        "rows":            row_count,
        "size_kb":         round(len(csv_bytes) / 1024, 2),
        "generated_at":    today,
        "lambda_triggered":lambda_result is not None,
        "lambda_response": lambda_result,
    }


# ── Export to S3 (Excel) ──────────────────────────────────────────────────────

@router.post("/export/excel", summary="Export multi-sheet Excel report → AWS S3")
async def export_excel(
    start_date: Optional[date] = Query(None),
    end_date:   Optional[date] = Query(None),
):
    """
    Generate a multi-sheet Excel workbook using Pandas ExcelWriter.
    Sheets: Department | Payments | Staff Workload | Appointment Trends
    Uploads to S3 and returns pre-signed download URL.
    """
    dept    = await department_report(start_date, end_date)
    revenue = await payment_report(start_date, end_date)
    staff   = await staff_workload_report()
    trends  = await appointment_trend_report()

    combined = {
        "by_department":  dept.get("by_department", []),
        "daily_trend":    dept.get("daily_trend", []),
        "revenue":        revenue.get("by_department", []),
        "payment_methods":revenue.get("by_payment_method", []),
        "staff_workload": staff.get("doctors", []),
        "appt_trends":    trends.get("department_demand", []),
    }

    excel_bytes = to_excel_bytes(combined)
    today       = date.today().isoformat()
    filename    = f"hms-full-report-{today}.xlsx"

    s3_url = upload_report(
        excel_bytes, filename,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    if not s3_url:
        raise HTTPException(status_code=502, detail="Failed to upload Excel report to S3.")

    s3_key_path = f"reports/{date.today().year}/{date.today().month:02d}/{filename}"
    presigned   = generate_presigned_url(s3_key_path)

    publish_report_generated("excel-full", sum(len(v) for v in combined.values()), len(excel_bytes) / 1024)

    return {
        "message":       "Excel report generated and uploaded to S3.",
        "s3_url":        s3_url,
        "presigned_url": presigned,
        "filename":      filename,
        "sheets":        list(combined.keys()),
        "size_kb":       round(len(excel_bytes) / 1024, 2),
        "generated_at":  today,
    }


# ── List Stored Reports ───────────────────────────────────────────────────────

@router.get("/stored", summary="List all reports stored in AWS S3")
def list_stored_reports(prefix: str = Query("reports/", description="S3 prefix to filter")):
    reports = list_reports(prefix)
    return {"count": len(reports), "reports": reports}


# ── Pre-signed Download URL ───────────────────────────────────────────────────

@router.get("/download-url", summary="Get pre-signed S3 download URL for a report")
def get_download_url(
    s3_key:  str = Query(..., description="Full S3 object key"),
    expiry:  int = Query(3600, description="URL expiry in seconds"),
):
    url = generate_presigned_url(s3_key, expiry=expiry)
    if not url:
        raise HTTPException(status_code=404, detail="Could not generate URL. Check the S3 key.")
    return {"presigned_url": url, "expires_in_seconds": expiry}
