from fastapi import FastAPI
from app.database import Base, engine
from app.routes import auth

Base.metadata.create_all(bind=engine)

app = FastAPI(title="HMS — User Service", version="1.0.0")
app.include_router(auth.router, prefix="/auth", tags=["Auth"])

@app.get("/health")
def health():
    return {"service": "user_service", "status": "ok"}
