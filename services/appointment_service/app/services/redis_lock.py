"""
services/redis_lock.py
Redis SET NX slot locking — prevents double booking atomically.
"""

import json
import redis
from app.config import settings

_client = redis.from_url(settings.REDIS_URL, decode_responses=True)

SLOT_LOCK_TTL = 300      # 5-minute hold while user completes booking
CACHE_TTL     = 600      # 10-minute cache for available slots


def _lock_key(doctor_id, appt_date, appt_time) -> str:
    return f"slot:lock:{doctor_id}:{appt_date}:{appt_time}"


def _cache_key(doctor_id, appt_date) -> str:
    return f"slot:cache:{doctor_id}:{appt_date}"


def acquire_lock(doctor_id: int, appt_date: str, appt_time: str, held_by: str) -> bool:
    """Atomic SET NX — returns True if lock acquired, False if already held."""
    key = _lock_key(doctor_id, appt_date, appt_time)
    return bool(_client.set(key, held_by, nx=True, ex=SLOT_LOCK_TTL))


def release_lock(doctor_id: int, appt_date: str, appt_time: str):
    _client.delete(_lock_key(doctor_id, appt_date, appt_time))


def is_locked(doctor_id: int, appt_date: str, appt_time: str) -> bool:
    return _client.exists(_lock_key(doctor_id, appt_date, appt_time)) == 1


def cache_slots(doctor_id: int, appt_date: str, slots: list):
    _client.set(_cache_key(doctor_id, appt_date), json.dumps(slots), ex=CACHE_TTL)


def get_cached_slots(doctor_id: int, appt_date: str) -> list | None:
    data = _client.get(_cache_key(doctor_id, appt_date))
    return json.loads(data) if data else None


def invalidate_cache(doctor_id: int, appt_date: str):
    _client.delete(_cache_key(doctor_id, appt_date))
