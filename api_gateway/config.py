from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    SECRET_KEY: str = "change-me"
    ALGORITHM: str = "HS256"
    USER_SERVICE_URL: str        = "http://localhost:8001"
    PATIENT_SERVICE_URL: str     = "http://localhost:8002"
    STAFF_SERVICE_URL: str       = "http://localhost:8003"
    APPOINTMENT_SERVICE_URL: str = "http://localhost:8004"
    PAYMENT_SERVICE_URL: str     = "http://localhost:8005"
    REPORT_SERVICE_URL: str      = "http://localhost:8006"

    class Config:
        env_file = ".env"


settings = Settings()

# Route table — maps gateway prefix → downstream service URL
ROUTE_TABLE = {
    "/auth":         settings.USER_SERVICE_URL,
    "/patients":     settings.PATIENT_SERVICE_URL,
    "/staff":        settings.STAFF_SERVICE_URL,
    "/appointments": settings.APPOINTMENT_SERVICE_URL,
    "/payments":     settings.PAYMENT_SERVICE_URL,
    "/reports":      settings.REPORT_SERVICE_URL,
}

# Public routes that don't require JWT
PUBLIC_PATHS = {
    "/auth/register",
    "/auth/login",
    "/auth/refresh",
    "/health",
    "/docs",
    "/openapi.json",
}
