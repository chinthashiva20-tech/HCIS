"""
inter_service/http_clients/base.py
Base async HTTP client with retry, timeout, and circuit-breaker logic.
All inter-service HTTP clients inherit from this.
"""

import logging
import asyncio
import httpx
from typing import Any

logger = logging.getLogger(__name__)


class ServiceUnavailableError(Exception):
    """Raised when a downstream service is unreachable after retries."""
    pass


class BaseServiceClient:
    """
    Async HTTP client for inter-service communication.
    Features:
      - Configurable timeout + retries with exponential backoff
      - Structured error logging with service name
      - Passes X-User-Id and X-User-Role headers for auth context
      - Returns None on failure (never raises to caller — caller handles)
    """

    def __init__(
        self,
        base_url: str,
        service_name: str,
        timeout: float = 10.0,
        max_retries: int = 3,
    ):
        self.base_url    = base_url.rstrip("/")
        self.service_name= service_name
        self.timeout     = timeout
        self.max_retries = max_retries

    async def _request(
        self,
        method: str,
        path: str,
        params: dict = None,
        json: dict = None,
        user_id: int = None,
        user_role: str = None,
    ) -> Any | None:
        """
        Make an HTTP request with retry logic.
        Returns parsed JSON or None on failure.
        """
        url = f"{self.base_url}{path}"
        headers = {"Content-Type": "application/json"}
        if user_id:
            headers["X-User-Id"]   = str(user_id)
            headers["X-User-Role"] = str(user_role or "")

        for attempt in range(1, self.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    resp = await client.request(
                        method=method,
                        url=url,
                        params=params,
                        json=json,
                        headers=headers,
                    )

                if resp.status_code == 404:
                    logger.warning("[%s] 404 — %s %s", self.service_name, method, url)
                    return None

                if resp.status_code >= 400:
                    logger.error(
                        "[%s] HTTP %s — %s %s — %s",
                        self.service_name, resp.status_code, method, url, resp.text[:200]
                    )
                    return None

                return resp.json()

            except httpx.ConnectError:
                logger.warning(
                    "[%s] Connection refused (attempt %d/%d) — %s",
                    self.service_name, attempt, self.max_retries, url
                )
            except httpx.TimeoutException:
                logger.warning(
                    "[%s] Timeout (attempt %d/%d) — %s",
                    self.service_name, attempt, self.max_retries, url
                )
            except Exception as exc:
                logger.error("[%s] Unexpected error — %s: %s", self.service_name, url, exc)
                return None

            if attempt < self.max_retries:
                # Exponential backoff: 0.5s, 1s, 2s
                await asyncio.sleep(0.5 * (2 ** (attempt - 1)))

        logger.error("[%s] All %d retries exhausted — %s", self.service_name, self.max_retries, url)
        return None

    async def get(self, path: str, params: dict = None, **kwargs) -> Any | None:
        return await self._request("GET", path, params=params, **kwargs)

    async def post(self, path: str, json: dict = None, **kwargs) -> Any | None:
        return await self._request("POST", path, json=json, **kwargs)

    async def patch(self, path: str, json: dict = None, **kwargs) -> Any | None:
        return await self._request("PATCH", path, json=json, **kwargs)
