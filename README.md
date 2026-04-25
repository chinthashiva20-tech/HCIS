# Hospital Management System — Microservices v2
# (Django for data-heavy services + FastAPI for real-time services)

---

## Architecture

```
                     ┌─────────────────────────┐
                     │       API Gateway         │
                     │   FastAPI  · port 8000    │
                     │  JWT · RBAC · Rate limit  │
                     └────────────┬────────────┘
                                  │
     ┌──────────┬─────────────────┼─────────────────┬──────────┬──────────┐
     │          │                 │                  │          │          │
┌────▼────┐ ┌───▼──────────┐ ┌───▼──────────┐ ┌────▼────┐ ┌───▼────┐ ┌──▼──────┐
│  User   │ │   Patient    │ │    Staff     │ │ Appoint-│ │Payment │ │ Report  │
│ Service │ │   Service    │ │   Service    │ │  ment   │ │Service │ │ Service │
│FastAPI  │ │  ★ Django   │ │  ★ Django   │ │FastAPI  │ │FastAPI │ │FastAPI  │
│ :8001   │ │    :8002    │ │    :8003    │ │  :8004  │ │  :8005 │ │  :8006  │
│users_db │ │ patients_db │ │  staff_db   │ │appts_db │ │pays_db │ │HTTP read│
└─────────┘ └─────────────┘ └─────────────┘ └─────────┘ └────────┘ └─────────┘
                                  │
                    ┌─────────────▼────────────┐
                    │         RabbitMQ          │
                    │     Topic Exchange        │
                    │  patient.admitted         │
                    │  patient.discharged       │
                    │  appointment.created  ────┼──► payment_service (auto-invoice)
                    │  appointment.completed    │
                    │  appointment.cancelled    │
                    │  payment.completed        │
                    │  payment.refunded         │
                    └───────────────────────────┘
                                  │
                    ┌─────────────▼────────────┐
                    │          Redis            │
                    │   Slot locking (SET NX)   │
                    │   Available slot cache    │
                    └───────────────────────────┘
```

---

## Why Django for Patient & Staff Services?

| Feature | Benefit in HMS |
|---|---|
| **Django Admin** | Hospital admins manage patients, staff, schedules from a built-in GUI — zero frontend needed |
| **ORM + Migrations** | Complex model chains (Patient → TreatmentRecord, Staff → Schedule → AvailableSlot) managed cleanly |
| **django-filter** | Multi-field filtering (ward, status, gender, blood_group) with zero boilerplate |
| **DRF ViewSets** | CRUD + custom actions (discharge, critical, on-duty, by-department) in one clean class |
| **Inline Admin** | `ScheduleInline` + `AvailableSlotInline` — manage a doctor's entire weekly roster from one admin screen |

## Why FastAPI for Other Services?

| Service | Reason |
|---|---|
| **User Service** | Async JWT ops, simple auth model — FastAPI's speed shines |
| **Appointment Service** | Async Redis slot locking + async HTTP call to staff_service |
| **Payment Service** | Async RabbitMQ consumer (listens for appointment.created 24/7) |
| **Report Service** | Async HTTP calls to all services + Pandas/NumPy analytics |
| **API Gateway** | Async reverse proxy — must handle many concurrent connections |

---

## Services

| Service | Framework | Port | DB | Key Features |
|---------|-----------|------|----|---|
| API Gateway    | FastAPI  | 8000 | —           | JWT decode, RBAC, rate limit, health aggregation |
| User Service   | FastAPI  | 8001 | users_db    | Register, login, JWT issue/refresh/validate |
| Patient Service| **Django**| 8002 | patients_db | Patient CRUD, treatments, discharge, Django Admin |
| Staff Service  | **Django**| 8003 | staff_db    | Staff, schedules, slots, on-duty, Django Admin |
| Appointment    | FastAPI  | 8004 | appts_db    | Booking, Redis slot lock, status transitions |
| Payment        | FastAPI  | 8005 | payments_db | Invoices, payments, refunds, RabbitMQ consumer |
| Report         | FastAPI  | 8006 | HTTP reads  | Pandas analytics, S3 export |

---

## Quick Start

```bash
# 1. Clone and start all services
docker-compose up --build

# 2. Create Django superusers (for Admin panels)
docker exec -it hms_patient_service python manage.py createsuperuser
docker exec -it hms_staff_service   python manage.py createsuperuser

# 3. Access Django Admin panels
#    Patient Admin: http://localhost:8002/admin/
#    Staff Admin:   http://localhost:8003/admin/

# 4. All API requests go through the gateway
#    Register:  POST http://localhost:8000/auth/register
#    Login:     POST http://localhost:8000/auth/login
#    Patients:  GET  http://localhost:8000/patients/
#    Staff:     GET  http://localhost:8000/staff/
#    Book:      POST http://localhost:8000/appointments/
#    Pay:       POST http://localhost:8000/payments/pay
#    Reports:   GET  http://localhost:8000/reports/department
```

## Run Tests

```bash
# Patient Service (Django pytest)
cd services/patient_service
pytest tests/ -v

# Staff Service (Django pytest)
cd services/staff_service
pytest tests/ -v

# Appointment Service (FastAPI pytest)
cd services/appointment_service
pytest tests/ -v

# Payment Service (FastAPI pytest)
cd services/payment_service
pytest tests/ -v

# User Service (FastAPI pytest)
cd services/user_service
pytest tests/ -v
```

---

## Event Flow

```
1. POST /appointments/              → appointment_service
   → Redis SET NX (slot lock)
   → MySQL INSERT
   → RabbitMQ: appointment.created
        └─► payment_service consumes → auto-creates pending invoice

2. POST /payments/pay               → payment_service
   → MySQL UPDATE invoice → paid
   → RabbitMQ: payment.completed
        └─► report_service can aggregate revenue

3. POST /patients/<id>/discharge/   → patient_service (Django)
   → MySQL UPDATE patient → discharged
   → RabbitMQ: patient.discharged

4. GET /reports/export              → report_service
   → HTTP fetch from patient + appointment + payment services
   → Pandas + NumPy analytics
   → CSV → AWS S3
   → Returns S3 URL
```

---

## Django Admin Screens

**Patient Service Admin** (`http://localhost:8002/admin/`):
- `Patients` — list, search, filter by ward/status/gender, edit records, fieldsets
- `Treatment Records` — per-patient treatment history

**Staff Service Admin** (`http://localhost:8003/admin/`):
- `Staff` — full member records with inline schedule + slots editor
- `Schedules` — view all weekly shift assignments
- `Available Slots` — manage doctor availability windows
