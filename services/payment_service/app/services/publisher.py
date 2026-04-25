import json
import logging
import aio_pika
from app.config import settings

logger = logging.getLogger(__name__)
EXCHANGE = "hms.events"


async def publish_event(event_type: str, payload: dict):
    try:
        conn = await aio_pika.connect_robust(settings.RABBITMQ_URL)
        async with conn:
            ch = await conn.channel()
            exchange = await ch.declare_exchange(
                EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True
            )
            await exchange.publish(
                aio_pika.Message(
                    body=json.dumps({"event": event_type, "data": payload}).encode(),
                    content_type="application/json",
                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                ),
                routing_key=event_type,
            )
            logger.info("Published: %s", event_type)
    except Exception as exc:
        logger.error("Publish failed '%s': %s", event_type, exc)
