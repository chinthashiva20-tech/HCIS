"""
auth.py
JWT validation at the gateway level.
Decodes the token locally (same SECRET_KEY) — no round-trip to user_service
for every request. Only /auth/validate is called for full user lookup when needed.
"""

from jose import JWTError, jwt
from fastapi import HTTPException, status, Request
from config import settings, PUBLIC_PATHS


def get_token_from_request(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:]
    return None


def validate_token(token: str) -> dict:
    """
    Decode and validate JWT locally.
    Returns payload dict with user_id and role.
    """
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        if payload.get("type") != "access":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token type. Use access token.",
            )
        return {"user_id": payload.get("user_id"), "role": payload.get("role")}
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def is_public(path: str) -> bool:
    return path in PUBLIC_PATHS or path.startswith("/docs") or path.startswith("/openapi")


# Role-based access control rules
# Format: { "METHOD /prefix": [allowed_roles] }   — None means any authenticated user
RBAC_RULES: dict[str, list[str] | None] = {
    "POST /patients":          ["admin", "doctor", "receptionist"],
    "POST /patients/discharge":["admin", "doctor"],
    "GET /patients":           None,     # any authenticated user
    "POST /staff":             ["admin"],
    "DELETE /staff":           ["admin"],
    "GET /staff":              None,
    "POST /appointments":      None,
    "GET /appointments":       None,
    "POST /payments/pay":      ["admin", "receptionist"],
    "GET /payments":           None,
    "POST /reports/export":    ["admin"],
    "GET /reports":            None,
}


def check_rbac(method: str, path: str, role: str):
    """
    Check if the user's role is allowed for this route.
    Raises 403 if denied.
    """
    for rule_key, allowed_roles in RBAC_RULES.items():
        rule_method, rule_prefix = rule_key.split(" ", 1)
        if method == rule_method and path.startswith(rule_prefix):
            if allowed_roles is None:
                return   # any authenticated role allowed
            if role not in allowed_roles:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Role '{role}' is not permitted to {method} {path}.",
                )
            return
