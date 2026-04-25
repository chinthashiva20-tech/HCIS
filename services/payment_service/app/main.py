from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.database import Base, engine
from app.routes import payments
from app.services.consumer import start_consumer

_rabbit_conn = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _rabbit_conn
    Base.metadata.create_all(bind=engine)
    # Start consuming appointment.created events
    _rabbit_conn = await start_consumer()
    yield
    if _rabbit_conn:
        await _rabbit_conn.close()


app = FastAPI(title="HMS — Payment Service", version="1.0.0", lifespan=lifespan)
app.include_router(payments.router, prefix="/payments", tags=["Payments"])


@app.get("/health")
def health():
    return {"service": "payment_service", "status": "ok"}
