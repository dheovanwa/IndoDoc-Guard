from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1 import documents, review
from app.config import settings
from app.core.ocr import get_ocr_engine, is_ocr_ready
from app.core.pii_guard import get_pii_analyzer
from app.db.session import engine


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_ocr_engine()
    get_pii_analyzer()
    yield


app = FastAPI(title="IndoDoc-Guard API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(documents.router)
app.include_router(review.router)


def _check_db() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def _check_ocr_ready() -> bool:
    return is_ocr_ready()


@app.get("/health")
def health() -> JSONResponse:
    db_ok = _check_db()
    ocr_ready = _check_ocr_ready()
    payload = {
        "status": "ok" if db_ok else "degraded",
        "database": "ok" if db_ok else "error",
        "ocr_ready": ocr_ready,
    }
    return JSONResponse(content=payload, status_code=200 if db_ok else 503)
