"""
app/services/analytics.py — Report Service
Analytics engine using typed HTTP clients for all inter-service calls.
Pandas + NumPy for all computations.
"""

import io
import logging
import numpy as np
import pandas as pd
from datetime import date, timedelta

from app.config import settings

# Typed HTTP clients for inter-service communication
try:
    import sys, os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../../../../"))
    from inter_service.http_clients import (
        PatientServiceClient, StaffServiceClient,
        AppointmentServiceClient, PaymentServiceClient,
    )
    _USE_TYPED_CLIENTS = True
except ImportError:
    _USE_TYPED_CLIENTS = False

logger = logging.getLogger(__name__)


# ── Client factory ────────────────────────────────────────────────────────────

def _clients():
    if _USE_TYPED_CLIENTS:
        return (
            PatientServiceClient(settings.PATIENT_SERVICE_URL),
            StaffServiceClient(settings.STAFF_SERVICE_URL),
            AppointmentServiceClient(settings.APPOINTMENT_SERVICE_URL),
            PaymentServiceClient(settings.PAYMENT_SERVICE_URL),
        )
    return None, None, None, None


async def _raw_fetch(url: str, params: dict = None) -> list:
    """Fallback raw HTTP fetch when typed clients unavailable."""
    import httpx
    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
            return data.get("results", data) if isinstance(data, dict) else data
        except Exception as exc:
            logger.error("Raw fetch failed %s: %s", url, exc)
            return []


# ── Department Analytics ──────────────────────────────────────────────────────

async def department_report(start_date: date = None, end_date: date = None) -> dict:
    """
    Fetch patients via PatientServiceClient (HTTP GET /patients/).
    Compute department analytics with Pandas groupby + NumPy stats.
    """
    start_date = start_date or (date.today() - timedelta(days=30))
    end_date   = end_date   or date.today()

    patient_client, _, _, _ = _clients()

    if patient_client:
        result = await patient_client.list_patients(page_size=1000)
        raw    = result.get("results", []) if result else []
    else:
        raw = await _raw_fetch(
            f"{settings.PATIENT_SERVICE_URL}/patients/", {"page_size": 1000}
        )

    if not raw:
        return {"detail": "No patient data available."}

    df = pd.DataFrame(raw)
    df["admitted_at"]   = pd.to_datetime(df.get("admitted_at", pd.Series(dtype="object")))
    df["discharged_at"] = pd.to_datetime(df.get("discharged_at", pd.Series(dtype="object")))

    mask = (
        (df["admitted_at"].dt.date >= start_date) &
        (df["admitted_at"].dt.date <= end_date)
    )
    df = df[mask]
    if df.empty:
        return {"detail": f"No patients admitted between {start_date} and {end_date}."}

    discharged = df[df["discharged_at"].notna()].copy()
    if not discharged.empty:
        discharged["stay_days"] = (
            discharged["discharged_at"] - discharged["admitted_at"]
        ).dt.days

    dept_summary = []
    for ward, grp in df.groupby("ward"):
        disch_grp = discharged[discharged["ward"] == ward] if not discharged.empty else pd.DataFrame()
        avg_stay  = round(float(np.mean(disch_grp["stay_days"].values)), 1) if not disch_grp.empty else 0.0
        dept_summary.append({
            "ward":             ward,
            "total_patients":   len(grp),
            "discharged":       int((grp["status"] == "discharged").sum()),
            "critical":         int((grp["status"] == "critical").sum()),
            "active":           int((grp["status"] != "discharged").sum()),
            "avg_stay_days":    avg_stay,
            "std_stay_days":    round(float(np.std(disch_grp["stay_days"].values)), 2) if not disch_grp.empty else 0.0,
            "p90_stay_days":    float(np.percentile(disch_grp["stay_days"].values, 90)) if not disch_grp.empty else 0.0,
            "discharge_rate":   round((grp["status"] == "discharged").sum() / len(grp) * 100, 1),
            "gender_breakdown": grp["gender"].value_counts().to_dict(),
        })

    total_arr = np.array([d["total_patients"] for d in dept_summary])
    all_stays = discharged["stay_days"].values if not discharged.empty else np.array([])

    df["admission_date"] = df["admitted_at"].dt.date.astype(str)
    trend_df = (
        df.groupby("admission_date").size()
        .reset_index(name="admissions")
    )
    if len(trend_df) >= 3:
        trend_df["rolling_7d_avg"] = (
            trend_df["admissions"].rolling(window=7, min_periods=1).mean().round(1)
        )

    return {
        "period":        {"start": str(start_date), "end": str(end_date)},
        "overall": {
            "total_patients":        int(df.shape[0]),
            "total_discharged":      int((df["status"] == "discharged").sum()),
            "total_critical":        int((df["status"] == "critical").sum()),
            "avg_stay_days":         round(float(np.mean(all_stays)), 2) if len(all_stays) else 0.0,
            "median_stay_days":      float(np.median(all_stays)) if len(all_stays) else 0.0,
            "std_dev_stay":          round(float(np.std(all_stays)), 2) if len(all_stays) else 0.0,
            "p90_stay_days":         float(np.percentile(all_stays, 90)) if len(all_stays) else 0.0,
            "avg_patients_per_dept": round(float(np.mean(total_arr)), 1),
            "busiest_ward":          dept_summary[int(np.argmax(total_arr))]["ward"] if dept_summary else "",
            "quietest_ward":         dept_summary[int(np.argmin(total_arr))]["ward"] if dept_summary else "",
        },
        "by_department": dept_summary,
        "daily_trend":   trend_df.to_dict(orient="records"),
    }


# ── Payment Revenue Analytics ─────────────────────────────────────────────────

async def payment_report(start_date: date = None, end_date: date = None) -> dict:
    """Use PaymentServiceClient to fetch invoices + payments. NumPy revenue stats."""
    _, _, _, payment_client = _clients()

    if payment_client:
        invoices = await payment_client.list_invoices(page_size=1000) or []
        payments = await payment_client.list_payments(page_size=1000) or []
    else:
        invoices = await _raw_fetch(f"{settings.PAYMENT_SERVICE_URL}/payments/invoices", {"page_size": 1000})
        payments = await _raw_fetch(f"{settings.PAYMENT_SERVICE_URL}/payments/payments", {"page_size": 1000})

    inv_df = pd.DataFrame(invoices) if invoices else pd.DataFrame()
    pay_df = pd.DataFrame(payments) if payments else pd.DataFrame()

    total_billed    = round(float(np.sum(inv_df["total_amount"].values)), 2) if not inv_df.empty else 0.0
    total_collected = round(float(np.sum(
        pay_df[pay_df["status"] == "paid"]["amount"].values
    )), 2) if not pay_df.empty else 0.0
    total_pending   = round(float(np.sum(
        inv_df[inv_df["status"] == "pending"]["total_amount"].values
    )), 2) if not inv_df.empty else 0.0
    total_refunded  = round(float(np.sum(
        pay_df[pay_df["is_refunded"] == True]["refund_amount"].values
    )), 2) if not pay_df.empty else 0.0

    dept_revenue = []
    if not inv_df.empty and "department" in inv_df.columns:
        for dept, grp in inv_df.groupby("department"):
            paid = grp[grp["status"] == "paid"]
            dept_revenue.append({
                "department":   dept,
                "total_billed": round(float(np.sum(grp["total_amount"].values)), 2),
                "total_paid":   round(float(np.sum(paid["total_amount"].values)), 2),
                "avg_invoice":  round(float(np.mean(grp["total_amount"].values)), 2),
                "max_invoice":  round(float(np.max(grp["total_amount"].values)), 2),
                "invoice_count":len(grp),
            })

    method_breakdown = []
    if not pay_df.empty and "method" in pay_df.columns:
        for method, grp in pay_df[pay_df["status"] == "paid"].groupby("method"):
            method_breakdown.append({
                "method":       method,
                "total":        round(float(np.sum(grp["amount"].values)), 2),
                "count":        len(grp),
                "avg_amount":   round(float(np.mean(grp["amount"].values)), 2),
                "pct_of_total": round(float(np.sum(grp["amount"].values)) / total_collected * 100, 1)
                                if total_collected else 0.0,
            })

    return {
        "summary": {
            "total_billed":      total_billed,
            "total_collected":   total_collected,
            "total_pending":     total_pending,
            "total_refunded":    total_refunded,
            "net_revenue":       round(total_collected - total_refunded, 2),
            "collection_rate":   round(total_collected / total_billed * 100, 1) if total_billed else 0.0,
        },
        "by_department":     dept_revenue,
        "by_payment_method": method_breakdown,
    }


# ── Staff Workload ────────────────────────────────────────────────────────────

async def staff_workload_report() -> dict:
    """Use StaffServiceClient + AppointmentServiceClient. NumPy overload detection."""
    _, staff_client, appt_client, _ = _clients()

    if staff_client:
        doctor_data = await staff_client.get_all_doctors()
        doctors     = doctor_data.get("doctors", []) if doctor_data else []
    else:
        data    = await _raw_fetch(f"{settings.STAFF_SERVICE_URL}/staff/doctors/")
        doctors = data.get("doctors", data) if isinstance(data, dict) else data

    if appt_client:
        appt_data    = await appt_client.list_appointments(page_size=1000)
        appointments = appt_data.get("results", []) if appt_data else []
    else:
        appt_data    = await _raw_fetch(f"{settings.APPOINTMENT_SERVICE_URL}/appointments/", {"page_size": 1000})
        appointments = appt_data.get("results", appt_data) if isinstance(appt_data, dict) else appt_data

    appt_df  = pd.DataFrame(appointments) if appointments else pd.DataFrame()
    workload = []

    for doc in doctors:
        doc_id = doc["id"]
        if not appt_df.empty and "doctor_id" in appt_df.columns:
            doc_appts = appt_df[appt_df["doctor_id"] == doc_id]
            active    = int((doc_appts["status"].isin(["pending", "confirmed"])).sum())
            completed = int((doc_appts["status"] == "completed").sum())
            no_shows  = int((doc_appts["status"] == "no_show").sum())
        else:
            active = completed = no_shows = 0

        workload.append({
            "doctor_id":          doc_id,
            "doctor_name":        f"{doc.get('first_name','')} {doc.get('last_name','')}".strip(),
            "department":         doc.get("department", ""),
            "active_appointments":  active,
            "completed_appointments": completed,
            "no_show_count":      no_shows,
            "completion_rate":    round(completed / (completed + no_shows) * 100, 1)
                                  if (completed + no_shows) > 0 else 0.0,
        })

    loads    = np.array([w["active_appointments"] for w in workload])
    mean_load= float(np.mean(loads)) if len(loads) else 0
    std_load = float(np.std(loads))  if len(loads) else 0

    for w in workload:
        w["load_status"] = (
            "overloaded"     if w["active_appointments"] > mean_load + std_load
            else "normal"    if w["active_appointments"] >= max(0, mean_load - std_load)
            else "underutilised"
        )

    dept_summary = {}
    if workload:
        wl_df = pd.DataFrame(workload)
        for dept, grp in wl_df.groupby("department"):
            dept_summary[dept] = {
                "total_doctors":         len(grp),
                "total_active":          int(grp["active_appointments"].sum()),
                "avg_load":              round(float(grp["active_appointments"].mean()), 1),
                "overloaded":            int((grp["load_status"] == "overloaded").sum()),
                "underutilised":         int((grp["load_status"] == "underutilised").sum()),
            }

    return {
        "doctors":          workload,
        "department_summary": dept_summary,
        "overall_stats": {
            "total_doctors":          len(workload),
            "mean_active_per_doctor": round(mean_load, 1),
            "std_dev":                round(std_load, 2),
            "max_load":               int(np.max(loads)) if len(loads) else 0,
            "min_load":               int(np.min(loads)) if len(loads) else 0,
            "p75_load":               float(np.percentile(loads, 75)) if len(loads) else 0,
        },
    }


# ── Appointment Trends ────────────────────────────────────────────────────────

async def appointment_trend_report(days: int = 30) -> dict:
    """Use AppointmentServiceClient. Pandas time-series + NumPy peak-hour histogram."""
    _, _, appt_client, _ = _clients()

    if appt_client:
        data         = await appt_client.list_appointments(page_size=1000)
        appointments = data.get("results", []) if data else []
    else:
        data         = await _raw_fetch(f"{settings.APPOINTMENT_SERVICE_URL}/appointments/", {"page_size": 1000})
        appointments = data.get("results", data) if isinstance(data, dict) else data

    if not appointments:
        return {"detail": "No appointment data available."}

    df = pd.DataFrame(appointments)
    df["appointment_date"] = pd.to_datetime(df["appointment_date"])
    df["appointment_time"] = pd.to_datetime(df["appointment_time"], format="%H:%M:%S", errors="coerce")
    df["hour"]             = df["appointment_time"].dt.hour

    cutoff = pd.Timestamp(date.today() - timedelta(days=days))
    df     = df[df["appointment_date"] >= cutoff]

    daily = (
        df.groupby(df["appointment_date"].dt.date).size()
        .reset_index(name="bookings")
    )
    daily["appointment_date"] = daily["appointment_date"].astype(str)

    hour_counts, hour_bins = np.histogram(df["hour"].dropna().values, bins=range(0, 25))
    peak_hour = int(hour_bins[np.argmax(hour_counts)]) if len(hour_counts) else 9

    status_breakdown = df["status"].value_counts().to_dict() if "status" in df.columns else {}
    total            = len(df)
    cancel_rate      = round(status_breakdown.get("cancelled", 0) / total * 100, 1) if total else 0.0
    type_breakdown   = df["appointment_type"].value_counts().to_dict() if "appointment_type" in df.columns else {}
    dept_demand      = (
        df.groupby("department").size()
        .reset_index(name="appointments")
        .sort_values("appointments", ascending=False)
        .to_dict(orient="records")
    ) if "department" in df.columns else []

    return {
        "period_days":           days,
        "total_appointments":    total,
        "status_breakdown":      status_breakdown,
        "type_breakdown":        type_breakdown,
        "cancellation_rate_pct": cancel_rate,
        "peak_booking_hour":     f"{peak_hour:02d}:00",
        "daily_trend":           daily.to_dict(orient="records"),
        "department_demand":     dept_demand,
    }


# ── Correlation Analysis ──────────────────────────────────────────────────────

async def correlation_report() -> dict:
    """NumPy Pearson correlation + linear regression: admissions vs revenue."""
    patient_client, _, _, payment_client = _clients()

    if patient_client:
        pat_result = await patient_client.list_patients(page_size=1000)
        patients   = pat_result.get("results", []) if pat_result else []
    else:
        patients = await _raw_fetch(f"{settings.PATIENT_SERVICE_URL}/patients/", {"page_size": 1000})

    if payment_client:
        payments = await payment_client.list_payments(page_size=1000) or []
    else:
        payments = await _raw_fetch(f"{settings.PAYMENT_SERVICE_URL}/payments/payments", {"page_size": 1000})

    if not patients or not payments:
        return {"detail": "Insufficient data for correlation analysis."}

    pat_df = pd.DataFrame(patients)
    pay_df = pd.DataFrame(payments)

    pat_df["date"] = pd.to_datetime(pat_df["admitted_at"]).dt.date.astype(str)
    pay_df["date"] = pd.to_datetime(pay_df["created_at"]).dt.date.astype(str)

    daily_admissions = pat_df.groupby("date").size().reset_index(name="admissions")
    daily_revenue    = pay_df.groupby("date")["amount"].sum().reset_index(name="revenue")
    merged           = daily_admissions.merge(daily_revenue, on="date", how="inner")

    if len(merged) < 3:
        return {"detail": "Not enough overlapping days for correlation analysis."}

    x = merged["admissions"].values.astype(float)
    y = merged["revenue"].values.astype(float)

    correlation = float(np.corrcoef(x, y)[0, 1])
    A           = np.vstack([x, np.ones(len(x))]).T
    slope, intercept = np.linalg.lstsq(A, y, rcond=None)[0]

    return {
        "data_points":         len(merged),
        "pearson_correlation":  round(correlation, 4),
        "interpretation": (
            "Strong positive — revenue tracks admissions closely" if correlation > 0.7
            else "Moderate correlation" if correlation > 0.4
            else "Weak or no correlation"
        ),
        "regression": {
            "slope":     round(float(slope), 2),
            "intercept": round(float(intercept), 2),
            "formula":   f"revenue ≈ {round(float(slope),2)} × admissions + {round(float(intercept),2)}",
        },
        "daily_data": merged.to_dict(orient="records"),
    }


# ── Export helpers ────────────────────────────────────────────────────────────

def to_csv_bytes(data: dict, key: str = "by_department") -> bytes:
    rows = data.get(key, [data])
    return pd.DataFrame(rows).to_csv(index=False).encode("utf-8")


def to_excel_bytes(report_data: dict) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        for sheet_name, value in report_data.items():
            if isinstance(value, list) and value:
                pd.DataFrame(value).to_excel(
                    writer, sheet_name=str(sheet_name)[:31], index=False
                )
    buf.seek(0)
    return buf.read()
