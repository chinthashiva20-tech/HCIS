# HMS Inter-Service Communication Architecture

## Overview — 3 Communication Patterns

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        PATTERN 1: HTTP (Sync)                           │
│  Request → Response. Used when you need data NOW to complete a request. │
│                                                                         │
│   appointment_service ──GET /staff/{id}/slots/──► staff_service         │
│   appointment_service ──GET /patients/{id}   ──► patient_service        │
│   report_service      ──GET /patients/       ──► patient_service        │
│   report_service      ──GET /staff/doctors/  ──► staff_service          │
│   report_service      ──GET /appointments/   ──► appointment_service    │
│   report_service      ──GET /payments/       ──► payment_service        │
│   api_gateway         ──GET /auth/validate   ──► user_service           │
└─────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────┐
│                     PATTERN 2: RabbitMQ (Async)                         │
│  Publish → Subscribe. Used when you don't need a response immediately.  │
│                                                                         │
│   patient_service  ──► patient.admitted       ──► report_service        │
│   patient_service  ──► patient.discharged     ──► report_service        │
│   appointment_service ─► appointment.created  ──► payment_service       │
│   appointment_service ─► appointment.completed──► report_service        │
│   appointment_service ─► appointment.cancelled──► payment_service       │
│   payment_service  ──► payment.completed      ──► report_service        │
│   payment_service  ──► payment.refunded       ──► report_service        │
└─────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────┐
│                     PATTERN 3: Redis (Shared State)                     │
│  Used for: slot locking + available slot caching                        │
│                                                                         │
│   appointment_service ──SET NX──► Redis (slot lock)                     │
│   appointment_service ──GET    ──► Redis (cached slots from staff_svc)  │
│   appointment_service ──DEL    ──► Redis (release on cancel/complete)   │
└─────────────────────────────────────────────────────────────────────────┘
```

## Full Interaction Map

```
                           API Gateway (8000)
                          JWT decode + RBAC
                                │
          ┌──────────┬──────────┼──────────────┬───────────┬──────────┐
          │          │          │               │           │          │
       User Svc   Patient Svc Staff Svc    Appt Svc   Payment Svc Report Svc
        (8001)     (8002)    (8003)         (8004)       (8005)    (8006)
        FastAPI    Django    Django          FastAPI      FastAPI   FastAPI
          │          │          │               │           │          │
          │          │    ┌─────┤ HTTP: slots   │           │          │
          │          │    │     └───────────────┤           │          │
          │          │    │                     │           │          │
          │          │    └─HTTP: doctor list───►           │          │
          │          │                          │           │          │
          │          │    RabbitMQ Events:       │           │          │
          │          ├──► patient.admitted  ─────────────────────────► │
          │          ├──► patient.discharged────────────────────────► │
          │          │                          │           │          │
          │          │                     ─────► appointment.created  │
          │          │                     │    ├──────────────────────┤
          │          │                     │    │   payment_service    │
          │          │                     │    │   consumes →         │
          │          │                     │    │   auto-create invoice│
          │          │                     │    │                      │
          │          │                     ─────► appointment.completed│
          │          │                          ├──────────────────────► report_svc
          │          │                          │                      │
          │          │                      payment.completed ─────────►
          │          │                                                  │
          │          ◄──────────────── HTTP: GET /patients/ ───────────┤
          │          │                                                  │
          │          │             ◄─ HTTP: GET /staff/doctors/ ────────┤
          │          │                                                  │
          │          │                        ◄─ HTTP: GET /appts/ ─────┤
          │          │                                    ◄─ HTTP: GET /payments/ ─┤
          │          │
          │    Redis:│
          │    appointment_service:
          │    ├── SET NX slot:lock:{doc_id}:{date}:{time}
          │    ├── GET slot:cache:{doc_id}:{date}
          │    └── DEL on cancel/complete
          │
          └── JWT validate: api_gateway ──GET /auth/validate──► user_service
```

## Event Contract Table

| Event                  | Publisher            | Consumer(s)                     | Trigger                          |
|------------------------|----------------------|---------------------------------|----------------------------------|
| patient.admitted       | patient_service      | report_service                  | POST /patients/ (admit)          |
| patient.discharged     | patient_service      | report_service                  | POST /patients/<id>/discharge/   |
| appointment.created    | appointment_service  | payment_service, report_service | POST /appointments/ (book)       |
| appointment.completed  | appointment_service  | report_service                  | POST /appointments/<id>/complete |
| appointment.cancelled  | appointment_service  | payment_service                 | POST /appointments/<id>/cancel   |
| payment.completed      | payment_service      | report_service                  | POST /payments/pay               |
| payment.refunded       | payment_service      | report_service                  | POST /payments/<id>/refund       |
```
