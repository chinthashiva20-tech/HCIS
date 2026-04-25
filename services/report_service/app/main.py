from fastapi import FastAPI
from app.routes import reports

app = FastAPI(title="HMS — Report Service", version="1.0.0")
app.include_router(reports.router, prefix="/reports", tags=["Reports"])

@app.get("/health")
def health():
    return {"service": "report_service", "status": "ok"}
