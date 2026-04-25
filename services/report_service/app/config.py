from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    SECRET_KEY: str = "change-me"
    ALGORITHM: str = "HS256"
    RABBITMQ_URL: str = "amqp://guest:guest@localhost:5672/"
    PATIENT_SERVICE_URL: str = "http://localhost:8002"
    STAFF_SERVICE_URL: str = "http://localhost:8003"
    APPOINTMENT_SERVICE_URL: str = "http://localhost:8004"
    PAYMENT_SERVICE_URL: str = "http://localhost:8005"
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    AWS_REGION: str = "ap-south-1"
    AWS_S3_BUCKET: str = "presbyterian-hms-reports"
    class Config:
        env_file = ".env"

settings = Settings()
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    AWS_REGION: str = "ap-south-1"
    AWS_S3_BUCKET: str = "presbyterian-hms-reports"
    AWS_LAMBDA_FUNCTION: str = "hms-report-generator"
