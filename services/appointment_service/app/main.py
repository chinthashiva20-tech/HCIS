from fastapi import FastAPI
from app.database import Base, engine
from app.routes import appointments

Base.metadata.create_all(bind=engine)

app = FastAPI(title="HMS — Appointment Service", version="1.0.0")
app.include_router(appointments.router, prefix="/appointments", tags=["Appointments"])

@app.get("/health")
def health():
    return {"service": "appointment_service", "status": "ok"}
