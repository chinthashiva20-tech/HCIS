from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    DB_HOST: str = "localhost"
    DB_PORT: int = 3306
    DB_USER: str = "root"
    DB_PASSWORD: str = ""
    DB_NAME: str = "appointments_db"
    SECRET_KEY: str = "change-me"
    ALGORITHM: str = "HS256"
    RABBITMQ_URL: str = "amqp://guest:guest@localhost:5672/"
    REDIS_URL: str = "redis://localhost:6379/0"
    STAFF_SERVICE_URL: str = "http://localhost:8003"
    class Config:
        env_file = ".env"

settings = Settings()
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    AWS_REGION: str = "ap-south-1"
    AWS_SQS_DLQ_URL: str = ""
    AWS_SNS_APPOINTMENT_TOPIC: str = ""
