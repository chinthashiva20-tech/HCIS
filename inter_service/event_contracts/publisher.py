"""
inter_service/event_contracts/publisher.py

Typed RabbitMQ publisher.
Validates event payload against Pydantic schema before publishing.
Supports both sync (pika — Django services) and async (aio_pika — FastAPI services).
"""

import json
import logging
from typing import Type
from pydantic import BaseModel

logger = logging.getLogger(__name__)
EXCHANGE = "hms.events"


# ── Async publisher (FastAPI services) ───────────────────────────────────────

async def publish_typed_event_async(
    rabbitmq_url: str,
    routing_key: str,
    event: BaseModel,
) -> bool:
    """
    Async RabbitMQ publish using aio_pika.
    Validates the event against its Pydantic schema before publishing.

    Args:
        rabbitmq_url: amqp://user:pass@host:port/
        routing_key:  e.g. 'appointment.created'
        event:        Pydantic model instance (validated payload)

    Returns True if published, False on error.
    """
    import aio_pika

    try:
        conn = await aio_pika.connect_robust(rabbitmq_url)
        async with conn:
            channel  = await conn.channel()
            exchange = await channel.declare_exchange(
                EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True
            )
            body = json.dumps({
                "event":   routing_key,
                "data":    event.model_dump(),
            }).encode("utf-8")

            await exchange.publish(
                aio_pika.Message(
                    body=body,
                    content_type="application/json",
                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                ),
                routing_key=routing_key,
            )
            logger.info("Published typed event [%s]: %s", routing_key, event.model_dump())
            return True

    except Exception as exc:
        logger.error("Failed to publish [%s]: %s", routing_key, exc)
        return False


# ── Sync publisher (Django services using pika) ───────────────────────────────

def publish_typed_event_sync(
    host: str,
    port: int,
    user: str,
    password: str,
    routing_key: str,
    event: BaseModel,
) -> bool:
    """
    Synchronous RabbitMQ publish using pika.
    Used by Django services (patient_service, staff_service).

    Args:
        host, port, user, password: RabbitMQ connection params
        routing_key: e.g. 'patient.admitted'
        event:       Pydantic model instance
    """
    import pika

    try:
        credentials = pika.PlainCredentials(user, password)
        params = pika.ConnectionParameters(
            host=host, port=port, credentials=credentials,
            connection_attempts=3, retry_delay=1,
        )
        connection = pika.BlockingConnection(params)
        channel    = connection.channel()

        channel.exchange_declare(
            exchange=EXCHANGE, exchange_type="topic", durable=True
        )

        body = json.dumps({
            "event": routing_key,
            "data":  event.model_dump(),
        })

        channel.basic_publish(
            exchange=EXCHANGE,
            routing_key=routing_key,
            body=body,
            properties=pika.BasicProperties(
                content_type="application/json",
                delivery_mode=pika.DeliveryMode.Persistent,
            ),
        )
        connection.close()
        logger.info("Published typed event [%s]: %s", routing_key, event.model_dump())
        return True

    except Exception as exc:
        logger.error("Failed to publish [%s]: %s", routing_key, exc)
        return False
