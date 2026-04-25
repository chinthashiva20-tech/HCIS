"""
API Gateway — main.py

Responsibilities:
  1. Single entry point for all clients (port 8000)
  2. JWT validation on every non-public request
  3. Role-based access control (RBAC)
  4. Rate limiting (slowapi)
  5. Reverse proxy — forwards requests to the correct downstream service
  6. Injects X-User-Id and X-User-Role headers for downstream services
  7. Health aggregation — /health checks all services
"""

import logging
import httpx
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Response, HTTPException, status
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from config import settings, ROUTE_TABLE, PUBLIC_PATHS
from auth import get_token_from_request, validate_token, check_rbac, is_public

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("api_gateway")

limiter = Limiter(key_func=get_remote_address)

_http_client: httpx.AsyncClient | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _http_client
    _http_client = httpx.AsyncClient(timeout=30.0)
    logger.info("API Gateway started. Routes: %s", list(ROUTE_TABLE.keys()))
    yield
    await _http_client.aclose()
    logger.info("API Gateway shut down.")


app = FastAPI(
    title="HMS — API Gateway",
    description="Single entry point for the Hospital Management System microservices.",
    version="1.0.0",
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


# ── Health Aggregation ────────────────────────────────────────────────────────

@app.get("/health", tags=["Gateway"])
async def health():
    """Ping all downstream services and aggregate their health status."""
    service_urls = {
        "user_service":        settings.USER_SERVICE_URL,
        "patient_service":     settings.PATIENT_SERVICE_URL,
        "staff_service":       settings.STAFF_SERVICE_URL,
        "appointment_service": settings.APPOINTMENT_SERVICE_URL,
        "payment_service":     settings.PAYMENT_SERVICE_URL,
        "report_service":      settings.REPORT_SERVICE_URL,
    }
    results = {}
    for name, url in service_urls.items():
        try:
            resp = await _http_client.get(f"{url}/health", timeout=3.0)
            results[name] = "ok" if resp.status_code == 200 else "degraded"
        except Exception:
            results[name] = "unreachable"

    overall = "ok" if all(v == "ok" for v in results.values()) else "degraded"
    return {"gateway": "ok", "overall": overall, "services": results}


# ── Main Proxy Handler ────────────────────────────────────────────────────────

@app.api_route(
    "/{full_path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    tags=["Proxy"],
    include_in_schema=False,
)
@limiter.limit("200/minute")
async def proxy(request: Request, full_path: str):
    """
    Catch-all reverse proxy.

    Flow:
      1. Check if path is public → skip auth
      2. Validate JWT → extract user_id + role
      3. RBAC check → reject if role not allowed
      4. Find downstream service from ROUTE_TABLE
      5. Forward request with original body, headers, query params
      6. Inject X-User-Id and X-User-Role headers
      7. Stream response back to client
    """
    path = f"/{full_path}"

    # ── Step 1: Auth ──────────────────────────────────────────────────────────
    user_id, user_role = None, None
    if not is_public(path):
        token = get_token_from_request(request)
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing Authorization header. Use: Bearer <token>",
                headers={"WWW-Authenticate": "Bearer"},
            )
        token_data = validate_token(token)
        user_id  = token_data["user_id"]
        user_role= token_data["role"]

        # ── Step 2: RBAC ──────────────────────────────────────────────────────
        check_rbac(request.method, path, user_role)

    # ── Step 3: Route resolution ──────────────────────────────────────────────
    target_base = None
    for prefix, service_url in ROUTE_TABLE.items():
        if path.startswith(prefix):
            target_base = service_url
            break

    if not target_base:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No service registered for path '{path}'.",
        )

    # ── Step 4: Build downstream URL ──────────────────────────────────────────
    query_string = request.url.query
    target_url   = f"{target_base}{path}"
    if query_string:
        target_url = f"{target_url}?{query_string}"

    # ── Step 5: Forward headers ───────────────────────────────────────────────
    forward_headers = dict(request.headers)
    forward_headers.pop("host", None)      # remove host — httpx sets it
    if user_id:
        forward_headers["X-User-Id"]   = str(user_id)
        forward_headers["X-User-Role"] = str(user_role)

    # ── Step 6: Forward request ───────────────────────────────────────────────
    body = await request.body()
    try:
        downstream_resp = await _http_client.request(
            method=request.method,
            url=target_url,
            headers=forward_headers,
            content=body,
        )
    except httpx.ConnectError:
        logger.error("Service unreachable: %s", target_url)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Downstream service is unreachable. Please try again later.",
        )
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Downstream service timed out.",
        )

    # ── Step 7: Return response ───────────────────────────────────────────────
    logger.info(
        "%s %s → %s [%s] user_id=%s role=%s",
        request.method, path, target_url,
        downstream_resp.status_code, user_id, user_role,
    )

    excluded_headers = {"transfer-encoding", "content-encoding", "content-length"}
    response_headers = {
        k: v for k, v in downstream_resp.headers.items()
        if k.lower() not in excluded_headers
    }
    response_headers["X-Served-By"] = "hms-api-gateway"

    return Response(
        content=downstream_resp.content,
        status_code=downstream_resp.status_code,
        headers=response_headers,
        media_type=downstream_resp.headers.get("content-type", "application/json"),
    )
