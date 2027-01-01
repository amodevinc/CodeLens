import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import Base, engine
from app.routers import auth as auth_router
from app.routers import reviews as reviews_router

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="CodeLens API",
    description="AI-powered code review service -- FastAPI + JWT auth + pluggable LLM/rule-based review engine.",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        os.getenv("FRONTEND_ORIGIN", "http://localhost:5173"),
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router.router)
app.include_router(reviews_router.router)


@app.get("/health")
def health():
    return {"status": "ok", "ai_available": bool(os.getenv("OPENAI_API_KEY"))}
