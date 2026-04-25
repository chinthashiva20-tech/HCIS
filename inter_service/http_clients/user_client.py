"""
inter_service/http_clients/user_client.py

HTTP client for user_service (FastAPI, port 8001).
Used exclusively by:
  - api_gateway: validate JWT tokens and fetch user context
    (Note: gateway validates tokens locally via JWT decode — 
     this client is used only for full user lookup when needed)
"""

from .base import BaseServiceClient


class UserServiceClient(BaseServiceClient):

    def __init__(self, base_url: str):
        super().__init__(base_url, service_name="user_service", timeout=5.0, max_retries=2)

    async def validate_token(self, token: str) -> dict | None:
        """
        GET /auth/validate?token={token}
        Returns { user_id, role, valid: true } or None.

        Called by:
          - api_gateway: on each incoming request when local JWT decode
            passes but full user record is needed (e.g. role change detection)
        """
        return await self.get("/auth/validate", params={"token": token})

    async def get_user_by_id(self, user_id: int, token: str) -> dict | None:
        """
        GET /auth/me?token={token}
        Returns full user record.

        Called by:
          - api_gateway: enrich request context with user role for RBAC
        """
        return await self.get("/auth/me", params={"token": token})
