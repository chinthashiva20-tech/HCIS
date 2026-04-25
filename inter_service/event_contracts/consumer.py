"""
inter_service/event_contracts/consumer.py

Typed async RabbitMQ consumer.
Parses incoming event payloads against Pydantic schemas,
then dispatches to registered handler functions.

Used by:
  - payment_service: consumes appointment.created → auto-create invoice
                     consumes appointment.cancelled → cancel pending invoice
  - report_service:  consumes all events for real-time analytics cache invalidation
"""

import json
import logging
from typing import Callable, Awaitable, Type
from pydantic import BaseModel, ValidationError

import aio_pika

from .events import (
    RoutingKey,
    PatientAdmittedEvent, PatientDischargedEvent,
    AppointmentCreatedEvent, AppointmentCompletedEvent, AppointmentCancelledEvent,
    PaymentCompletedEvent, PaymentRefundedEvent,
)

logger = logging.getLogger(__name__)

EXCHANGE = "hms.events"

# Map routing key → Pydantic event schema
EVENT_SCHEMA_MAP: dict[str, Type[BaseModel]] = {
    RoutingKey.PATIENT_ADMITTED:      PatientAdmittedEvent,
    RoutingKey.PATIENT_DISCHARGED:    PatientDischargedEvent,
    RoutingKey.APPOINTMENT_CREATED:   AppointmentCreatedEvent,
    RoutingKey.APPOINTMENT_COMPLETED: AppointmentCompletedEvent,
    RoutingKey.APPOINTMENT_CANCELLED: AppointmentCancelledEvent,
    RoutingKey.PAYMENT_COMPLETED:     PaymentCompletedEvent,
    RoutingKey.PAYMENT_REFUNDED:      PaymentRefundedEvent,
}


class EventConsumer:
    """
    Typed RabbitMQ consumer with handler registration.

    Usage (payment_service):
        consumer = EventConsumer(settings.RABBITMQ_URL, queue_name="payment_service.events")
        consumer.register(RoutingKey.APPOINTMENT_CREATED, handle_appointment_created)
        consumer.register(RoutingKey.APPOINTMENT_CANCELLED, handle_appointment_cancelled)
        await consumer.start(routing_keys=[
            RoutingKey.APPOINTMENT_CREATED,
            RoutingKey.APPOINTMENT_CANCELLED,
        ])
    """

    def __init__(self, rabbitmq_url: str, queue_name: str):
        self.rabbitmq_url = rabbitmq_url
        self.queue_name   = queue_name
        self._handlers: dict[str, Callable] = {}
        self._connection = None

    def register(self, routing_key: str, handler: Callable[..., Awaitable[None]]):
        """Register an async handler for a routing key."""
        self._handlers[routing_key] = handler
        logger.info("Registered handler for [%s]", routing_key)

    async def start(self, routing_keys: list[str]):
        """
        Connect to RabbitMQ, declare exchange + queue, bind routing keys,
        and start consuming messages.
        """
        self._connection = await aio_pika.connect_robust(self.rabbitmq_url)
        channel  = await self._connection.channel()
        await channel.set_qos(prefetch_count=10)

        exchange = await channel.declare_exchange(
            EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True
        )
        queue = await channel.declare_queue(self.queue_name, durable=True)

        for key in routing_keys:
            await queue.bind(exchange, routing_key=key)
            logger.info("Queue [%s] bound to routing key [%s]", self.queue_name, key)

        await queue.consume(self._dispatch)
        logger.info("Consumer started on queue [%s]", self.queue_name)
        return self._connection

    async def _dispatch(self, message: aio_pika.IncomingMessage):
        """Parse, validate, and dispatch a received message."""
        async with message.process(requeue=False):
            try:
                body       = json.loads(message.body)
                event_type = body.get("event", "")
                data       = body.get("data", {})

                # Validate against Pydantic schema
                schema = EVENT_SCHEMA_MAP.get(event_type)
                if schema:
                    try:
                        validated = schema(**data)
                    except ValidationError as exc:
                        logger.error(
                            "Event validation failed [%s]: %s", event_type, exc
                        )
                        return
                else:
                    validated = data  # unknown event — pass raw dict
                    logger.warning("No schema registered for event [%s]", event_type)

                # Call registered handler
                handler = self._handlers.get(event_type)
                if handler:
                    await handler(validated)
                else:
                    logger.warning("No handler registered for [%s]", event_type)

            except Exception as exc:
                logger.error("Consumer dispatch error: %s", exc)

    async def stop(self):
        if self._connection:
            await self._connection.close()
            logger.info("Consumer connection closed.")


# ── Pre-built consumers for each service ─────────────────────────────────────

def build_payment_service_consumer(rabbitmq_url: str) -> EventConsumer:
    """
    Factory for payment_service consumer.
    Listens to appointment.created and appointment.cancelled.
    """
    return EventConsumer(
        rabbitmq_url=rabbitmq_url,
        queue_name="payment_service.appointments",
    )


def build_report_service_consumer(rabbitmq_url: str) -> EventConsumer:
    """
    Factory for report_service consumer.
    Listens to all events for real-time metrics updates.
    """
    return EventConsumer(
        rabbitmq_url=rabbitmq_url,
        queue_name="report_service.all_events",
    )
