"""
utils/publisher.py
Synchronous RabbitMQ publisher using pika.
Called from Django views/signals after DB writes.
"""

import json
import logging
import pika
from django.conf import settings

logger   = logging.getLogger(__name__)
EXCHANGE = "hms.events"


def publish_event(event_type: str, payload: dict):
    """
    Publish a domain event to RabbitMQ topic exchange.
    Fire-and-forget — does not block the request.
    Errors are logged but never raised to the caller.
    """
    try:
        credentials = pika.PlainCredentials(
            settings.RABBITMQ_USER, settings.RABBITMQ_PASS
        )
        params = pika.ConnectionParameters(
            host=settings.RABBITMQ_HOST,
            port=settings.RABBITMQ_PORT,
            credentials=credentials,
            connection_attempts=3,
            retry_delay=1,
        )
        connection = pika.BlockingConnection(params)
        channel    = connection.channel()

        channel.exchange_declare(
            exchange=EXCHANGE, exchange_type="topic", durable=True
        )
        channel.basic_publish(
            exchange=EXCHANGE,
            routing_key=event_type,
            body=json.dumps({"event": event_type, "data": payload}),
            properties=pika.BasicProperties(
                content_type="application/json",
                delivery_mode=pika.DeliveryMode.Persistent,
            ),
        )
        connection.close()
        logger.info("Published RabbitMQ event: %s", event_type)

    except Exception as exc:
        logger.error("Failed to publish event '%s': %s", event_type, exc)
