"""
app/services/consumer.py — Payment Service
Typed RabbitMQ consumer using the shared EventConsumer framework.

Listens for:
  - appointment.created  → auto-create pending invoice
  - appointment.cancelled → cancel pending invoice (if unpaid)
"""

import logging
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models.payment import Invoice, PaymentStatus

logger = logging.getLogger(__name__)


def _calculate_total(consultation_fee: float = 500.0, tax_percent: float = 18.0) -> float:
    return round(consultation_fee + consultation_fee * (tax_percent / 100), 2)


def _next_invoice_number(db: Session) -> str:
    count = db.query(Invoice).count()
    return f"INV{(count + 1):07d}"


# ── Event Handlers ────────────────────────────────────────────────────────────

async def handle_appointment_created(event) -> None:
    """
    Triggered by: appointment_service publishes appointment.created
    Action: Auto-create a pending invoice for the new appointment.

    This is the core inter-service data flow:
      appointment_service → RabbitMQ → payment_service → creates Invoice in payments_db
    """
    db: Session = SessionLocal()
    try:
        existing = db.query(Invoice).filter(
            Invoice.appointment_id == event.appointment_id
        ).first()
        if existing:
            logger.info("Invoice already exists for appointment %d", event.appointment_id)
            return

        invoice = Invoice(
            invoice_number   = _next_invoice_number(db),
            appointment_id   = event.appointment_id,
            patient_id       = event.patient_id,
            patient_name     = event.patient_name,
            doctor_id        = event.doctor_id,
            doctor_name      = event.doctor_name,
            department       = event.department,
            consultation_fee = 500.0,
            status           = PaymentStatus.pending,
        )
        invoice.total_amount = _calculate_total(invoice.consultation_fee)
        db.add(invoice)
        db.commit()
        logger.info(
            "Auto-created invoice %s for appointment %d (patient %d)",
            invoice.invoice_number, event.appointment_id, event.patient_id
        )
    except Exception as exc:
        db.rollback()
        logger.error("handle_appointment_created error: %s", exc)
    finally:
        db.close()


async def handle_appointment_cancelled(event) -> None:
    """
    Triggered by: appointment_service publishes appointment.cancelled
    Action: Cancel pending invoice if payment hasn't been made yet.

    Prevents billing for cancelled appointments automatically.
    """
    db: Session = SessionLocal()
    try:
        invoice = db.query(Invoice).filter(
            Invoice.appointment_id == event.appointment_id,
            Invoice.status         == PaymentStatus.pending,
        ).first()
        if not invoice:
            logger.info(
                "No pending invoice for cancelled appointment %d", event.appointment_id
            )
            return

        invoice.status = PaymentStatus.cancelled
        db.commit()
        logger.info(
            "Cancelled invoice %s for appointment %d (reason: %s)",
            invoice.invoice_number, event.appointment_id, event.reason or "N/A"
        )
    except Exception as exc:
        db.rollback()
        logger.error("handle_appointment_cancelled error: %s", exc)
    finally:
        db.close()


# ── Consumer Setup ────────────────────────────────────────────────────────────

async def start_consumer():
    """
    Start the payment_service RabbitMQ consumer.
    Called from FastAPI lifespan on startup.

    Subscribes to:
      - appointment.created   → handle_appointment_created
      - appointment.cancelled → handle_appointment_cancelled
    """
    # Import here to avoid circular imports at module load
    import sys, os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../../../../"))

    try:
        from inter_service.event_contracts.consumer import (
            build_payment_service_consumer, RoutingKey,
        )
        from inter_service.event_contracts.events import RoutingKey

        consumer = build_payment_service_consumer(settings.RABBITMQ_URL)
        consumer.register(RoutingKey.APPOINTMENT_CREATED,   handle_appointment_created)
        consumer.register(RoutingKey.APPOINTMENT_CANCELLED, handle_appointment_cancelled)

        conn = await consumer.start(routing_keys=[
            RoutingKey.APPOINTMENT_CREATED,
            RoutingKey.APPOINTMENT_CANCELLED,
        ])
        logger.info("payment_service consumer started successfully.")
        return conn

    except ImportError:
        # Fallback to raw aio_pika if inter_service module not in path
        logger.warning("inter_service module not found. Using raw consumer fallback.")
        return await _raw_consumer_fallback()


async def _raw_consumer_fallback():
    """
    Raw aio_pika consumer fallback if inter_service package is not importable.
    Registers the same handlers but without typed schema validation.
    """
    import json
    import aio_pika

    EXCHANGE = "hms.events"
    QUEUE    = "payment_service.appointments"

    async def _dispatch(message: aio_pika.IncomingMessage):
        async with message.process():
            try:
                body       = json.loads(message.body)
                event_type = body.get("event", "")
                data       = body.get("data", {})

                if event_type == "appointment.created":
                    class _Event:
                        def __init__(self, d):
                            self.__dict__ = d
                    await handle_appointment_created(_Event(data))

                elif event_type == "appointment.cancelled":
                    class _Event:
                        def __init__(self, d):
                            self.__dict__ = d
                    await handle_appointment_cancelled(_Event(data))

            except Exception as exc:
                logger.error("Fallback consumer error: %s", exc)

    try:
        conn    = await aio_pika.connect_robust(settings.RABBITMQ_URL)
        channel = await conn.channel()
        await channel.set_qos(prefetch_count=10)
        exchange = await channel.declare_exchange(EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True)
        queue    = await channel.declare_queue(QUEUE, durable=True)
        await queue.bind(exchange, routing_key="appointment.created")
        await queue.bind(exchange, routing_key="appointment.cancelled")
        await queue.consume(_dispatch)
        logger.info("Fallback consumer started on queue [%s]", QUEUE)
        return conn
    except Exception as exc:
        logger.error("Fallback consumer startup failed: %s", exc)
        return None
