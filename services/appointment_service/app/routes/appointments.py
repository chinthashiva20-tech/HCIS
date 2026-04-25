import math
import httpx
from datetime import date, datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from typing import Optional

from app.database import get_db
from app.config import settings
from app.models.appointment import Appointment, AppointmentStatus
from app.schemas.appointment import (
    AppointmentCreate, AppointmentUpdate, AppointmentResponse,
    CancelRequest, TodaySummary, AvailableSlotsResponse, SlotInfo,
)
from app.services.redis_lock import (
    acquire_lock, release_lock, is_locked,
    cache_slots, get_cached_slots, invalidate_cache,
)
from app.services.publisher import publish_event

router = APIRouter()


def _next_token(db: Session, doctor_id: int, appt_date: date) -> int:
    count = db.query(Appointment).filter(
        Appointment.doctor_id == doctor_id,
        Appointment.appointment_date == appt_date,
    ).count()
    return count + 1


# ── Book Appointment ──────────────────────────────────────────────────────────

@router.post("/", response_model=AppointmentResponse, status_code=status.HTTP_201_CREATED)
async def book_appointment(data: AppointmentCreate, db: Session = Depends(get_db)):
    appt_date = str(data.appointment_date)
    appt_time = data.appointment_time.strftime("%H:%M")

    # Step 1 — Redis atomic slot lock (SET NX)
    locked = acquire_lock(data.doctor_id, appt_date, appt_time, held_by=str(data.patient_id))
    if not locked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This slot is currently being booked or already held. Please choose another time.",
        )

    try:
        # Step 2 — DB conflict check (belt-and-suspenders)
        conflict = db.query(Appointment).filter(
            Appointment.doctor_id == data.doctor_id,
            Appointment.appointment_date == data.appointment_date,
            Appointment.appointment_time == data.appointment_time,
            Appointment.status.in_(["pending", "confirmed"]),
        ).first()
        if conflict:
            release_lock(data.doctor_id, appt_date, appt_time)
            raise HTTPException(status_code=409, detail="Slot already booked.")

        # Step 3 — Create appointment
        appointment = Appointment(
            **data.model_dump(),
            token_number=_next_token(db, data.doctor_id, data.appointment_date),
        )
        db.add(appointment)
        db.commit()
        db.refresh(appointment)

        # Step 4 — Invalidate Redis slot cache for this doctor+date
        invalidate_cache(data.doctor_id, appt_date)

        # Step 5 — Publish event (payment_service will consume this)
        await publish_event("appointment.created", {
            "appointment_id": appointment.id,
            "patient_id": appointment.patient_id,
            "patient_name": appointment.patient_name,
            "doctor_id": appointment.doctor_id,
            "doctor_name": appointment.doctor_name,
            "department": appointment.department,
            "appointment_date": appt_date,
            "appointment_time": appt_time,
            "appointment_type": appointment.appointment_type,
        })

        return appointment

    except HTTPException:
        raise
    except Exception:
        release_lock(data.doctor_id, appt_date, appt_time)
        raise


# ── List / Search ─────────────────────────────────────────────────────────────

@router.get("/", response_model=dict)
def list_appointments(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: Optional[str] = None,
    appointment_type: Optional[str] = None,
    appointment_date: Optional[date] = None,
    department: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(Appointment)
    if status:
        query = query.filter(Appointment.status == status)
    if appointment_type:
        query = query.filter(Appointment.appointment_type == appointment_type)
    if appointment_date:
        query = query.filter(Appointment.appointment_date == appointment_date)
    if department:
        query = query.filter(Appointment.department == department)

    total = query.count()
    results = (
        query.order_by(Appointment.appointment_date, Appointment.appointment_time)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "count": total,
        "total_pages": math.ceil(total / page_size),
        "current_page": page,
        "results": [AppointmentResponse.model_validate(r) for r in results],
    }


@router.get("/today", response_model=TodaySummary)
def today_appointments(db: Session = Depends(get_db)):
    today = date.today()
    qs = db.query(Appointment).filter(Appointment.appointment_date == today).all()
    return TodaySummary(
        date=str(today),
        total=len(qs),
        pending=sum(1 for a in qs if a.status == AppointmentStatus.pending),
        confirmed=sum(1 for a in qs if a.status == AppointmentStatus.confirmed),
        completed=sum(1 for a in qs if a.status == AppointmentStatus.completed),
        appointments=[AppointmentResponse.model_validate(a) for a in qs],
    )


@router.get("/upcoming", response_model=dict)
def upcoming_appointments(db: Session = Depends(get_db)):
    today = date.today()
    next_week = today + timedelta(days=7)
    qs = db.query(Appointment).filter(
        Appointment.appointment_date >= today,
        Appointment.appointment_date <= next_week,
        Appointment.status.in_(["pending", "confirmed"]),
    ).order_by(Appointment.appointment_date, Appointment.appointment_time).all()
    return {
        "count": len(qs),
        "appointments": [AppointmentResponse.model_validate(a) for a in qs],
    }


@router.get("/by-doctor/{doctor_id}", response_model=dict)
def by_doctor(
    doctor_id: int,
    appt_date: Optional[date] = None,
    db: Session = Depends(get_db),
):
    query = db.query(Appointment).filter(Appointment.doctor_id == doctor_id)
    if appt_date:
        query = query.filter(Appointment.appointment_date == appt_date)
    qs = query.order_by(Appointment.appointment_date, Appointment.appointment_time).all()
    return {"count": len(qs), "appointments": [AppointmentResponse.model_validate(a) for a in qs]}


@router.get("/by-patient/{patient_id}", response_model=dict)
def by_patient(patient_id: int, db: Session = Depends(get_db)):
    qs = db.query(Appointment).filter(Appointment.patient_id == patient_id)\
        .order_by(Appointment.appointment_date.desc()).all()
    return {"count": len(qs), "appointments": [AppointmentResponse.model_validate(a) for a in qs]}


# ── Single Appointment ────────────────────────────────────────────────────────

@router.get("/{appointment_id}", response_model=AppointmentResponse)
def get_appointment(appointment_id: int, db: Session = Depends(get_db)):
    appt = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    return appt


@router.patch("/{appointment_id}", response_model=AppointmentResponse)
def reschedule(appointment_id: int, data: AppointmentUpdate, db: Session = Depends(get_db)):
    appt = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    if appt.status in ["cancelled", "completed"]:
        raise HTTPException(status_code=400, detail=f"Cannot reschedule a '{appt.status}' appointment.")
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(appt, field, value)
    db.commit()
    db.refresh(appt)
    return appt


# ── Status Transitions ────────────────────────────────────────────────────────

@router.post("/{appointment_id}/confirm", response_model=AppointmentResponse)
def confirm(appointment_id: int, db: Session = Depends(get_db)):
    appt = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    if appt.status != AppointmentStatus.pending:
        raise HTTPException(status_code=400, detail=f"Cannot confirm a '{appt.status}' appointment.")
    appt.status = AppointmentStatus.confirmed
    db.commit()
    db.refresh(appt)
    return appt


@router.post("/{appointment_id}/cancel", response_model=AppointmentResponse)
async def cancel(appointment_id: int, data: CancelRequest, db: Session = Depends(get_db)):
    appt = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    if appt.status in ["completed", "cancelled"]:
        raise HTTPException(status_code=400, detail=f"Cannot cancel a '{appt.status}' appointment.")
    appt.status = AppointmentStatus.cancelled
    appt.cancelled_reason = data.cancelled_reason or ""
    db.commit()
    db.refresh(appt)

    # Free Redis lock + bust cache
    appt_time = appt.appointment_time.strftime("%H:%M")
    release_lock(appt.doctor_id, str(appt.appointment_date), appt_time)
    invalidate_cache(appt.doctor_id, str(appt.appointment_date))

    await publish_event("appointment.cancelled", {
        "appointment_id": appt.id,
        "patient_id": appt.patient_id,
        "reason": appt.cancelled_reason,
    })
    return appt


@router.post("/{appointment_id}/complete", response_model=AppointmentResponse)
async def complete(appointment_id: int, db: Session = Depends(get_db)):
    appt = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    if appt.status not in ["confirmed", "pending"]:
        raise HTTPException(status_code=400, detail=f"Cannot complete a '{appt.status}' appointment.")
    appt.status = AppointmentStatus.completed
    db.commit()
    db.refresh(appt)

    await publish_event("appointment.completed", {
        "appointment_id": appt.id,
        "patient_id": appt.patient_id,
        "doctor_id": appt.doctor_id,
        "department": appt.department,
    })
    return appt


@router.post("/{appointment_id}/no-show", response_model=AppointmentResponse)
def no_show(appointment_id: int, db: Session = Depends(get_db)):
    appt = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    if appt.status not in ["confirmed", "pending"]:
        raise HTTPException(status_code=400, detail=f"Cannot mark no-show for '{appt.status}'.")
    appt.status = AppointmentStatus.no_show
    db.commit()
    db.refresh(appt)
    return appt


# ── Available Slots (Redis cached + staff_service lookup) ─────────────────────

@router.get("/available-slots/search", response_model=AvailableSlotsResponse)
async def available_slots(
    doctor_id: int = Query(...),
    appt_date: date = Query(...),
    db: Session = Depends(get_db),
):
    if appt_date < date.today():
        raise HTTPException(status_code=400, detail="Cannot query slots for past dates.")

    date_str = str(appt_date)

    # Serve from Redis cache if warm
    cached = get_cached_slots(doctor_id, date_str)
    if cached:
        open_count = sum(1 for s in cached if s["available"] and not s.get("held"))
        held_count = sum(1 for s in cached if s.get("held"))
        booked_count = sum(1 for s in cached if not s["available"] and not s.get("held"))
        return AvailableSlotsResponse(
            doctor_id=doctor_id, date=date_str,
            total_slots=len(cached), booked=booked_count,
            held=held_count, open=open_count,
            source="cache", slots=[SlotInfo(**s) for s in cached],
        )

    # Fetch doctor's availability from staff_service via HTTP
    async with httpx.AsyncClient() as client:
        try:
            resp = await client.get(
                f"{settings.STAFF_SERVICE_URL}/staff/{doctor_id}/slots/",
                timeout=5.0,
            )
            resp.raise_for_status()
            staff_slots = resp.json()
        except Exception:
            raise HTTPException(status_code=502, detail="Could not reach staff_service.")

    day_of_week = appt_date.weekday()
    day_slots = [s for s in staff_slots if s["day_of_week"] == day_of_week and s["is_active"]]

    if not day_slots:
        return AvailableSlotsResponse(
            doctor_id=doctor_id, date=date_str,
            total_slots=0, booked=0, held=0, open=0,
            source="db", slots=[],
        )

    # Build already-booked set from DB
    booked_times = {
        a.appointment_time.strftime("%H:%M")
        for a in db.query(Appointment).filter(
            Appointment.doctor_id == doctor_id,
            Appointment.appointment_date == appt_date,
            Appointment.status.in_(["pending", "confirmed"]),
        ).all()
    }

    # Generate all slot times and mark availability + Redis holds
    from datetime import datetime as dt, timedelta as td
    all_slots = []
    for avail in day_slots:
        current = dt.strptime(avail["start_time"], "%H:%M")
        end = dt.strptime(avail["end_time"], "%H:%M")
        delta = td(minutes=avail["slot_duration_minutes"])
        while current + delta <= end:
            t_str = current.strftime("%H:%M")
            booked = t_str in booked_times
            held = (not booked) and is_locked(doctor_id, date_str, t_str)
            all_slots.append(SlotInfo(time=t_str, available=not booked and not held, held=held))
            current += delta

    # Populate Redis cache
    cache_slots(doctor_id, date_str, [s.model_dump() for s in all_slots])

    booked_count = sum(1 for s in all_slots if not s.available and not s.held)
    held_count   = sum(1 for s in all_slots if s.held)
    open_count   = sum(1 for s in all_slots if s.available)

    return AvailableSlotsResponse(
        doctor_id=doctor_id, date=date_str,
        total_slots=len(all_slots), booked=booked_count,
        held=held_count, open=open_count,
        source="db", slots=all_slots,
    )
