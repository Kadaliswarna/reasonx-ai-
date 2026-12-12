from contextlib import asynccontextmanager
import logging
import os
import time
from collections import defaultdict, deque

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import text as sql_text
from sqlalchemy.exc import SQLAlchemyError

import ai
import logic
import store
from brief import build_structured_brief, format_brief_text
from models import AnalyseIn, Item, ReplyIn

load_dotenv()

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("reasonx.api")

@asynccontextmanager
async def lifespan(_app: FastAPI):
    status = ai.get_gemini_status()
    if status["configured"]:
        logger.info("Gemini API configured (model=%s)", status["model"])
    else:
        logger.warning("Gemini API is not configured (%s). Real AI analysis requires GEMINI_API_KEY.", status["status"])
    yield


app = FastAPI(title="reasonX AI", version="2.0.0", lifespan=lifespan)

origins = [o.strip().rstrip("/") for o in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:5175").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

MAX_REQUEST_BYTES = int(os.getenv("MAX_REQUEST_BYTES", str(512 * 1024)))
RATE_AUTH = int(os.getenv("RATE_LIMIT_AUTH_PER_MIN", "60"))
RATE_AI = int(os.getenv("RATE_LIMIT_AI_PER_MIN", "30"))
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


def _check_rate(bucket_key: str, limit: int) -> None:
    if limit <= 0 or os.getenv("DISABLE_RATE_LIMIT") == "1":
        return
    now = time.time()
    q = _rate_buckets[bucket_key]
    while q and q[0] <= now - 60.0:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(429, "Too many requests. Please wait a minute and try again.")
    q.append(now)


@app.middleware("http")
async def security_and_size_middleware(request: Request, call_next):
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_REQUEST_BYTES:
                return JSONResponse(
                    status_code=413,
                    content={"detail": f"Request payload too large (max {MAX_REQUEST_BYTES} bytes).", "code": "payload_too_large"},
                )
        except ValueError:
            return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length header.", "code": "bad_request"})

    path = request.url.path
    client_ip = request.client.host if request.client else "unknown"
    try:
        if path.startswith("/api/register") or path.startswith("/api/login") or path.startswith("/api/auth/forgot-password"):
            _check_rate(f"auth:{client_ip}", RATE_AUTH)
        elif path in ("/api/analyse", "/api/reply"):
            _check_rate(f"ai:{client_ip}", RATE_AI)
    except HTTPException as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail, "code": "rate_limited"})

    start_ts = time.time()
    response = await call_next(request)
    elapsed_ms = int((time.time() - start_ts) * 1000)
    logger.info("%s %s -> %s (%dms)", request.method, path, response.status_code, elapsed_ms)
    return response


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail, "code": f"http_{exc.status_code}"})


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError):
    errs = exc.errors()
    first = errs[0] if errs else {}
    loc = " -> ".join(str(x) for x in first.get("loc", []) if x != "body")
    msg = first.get("msg", "Invalid input.")
    detail = f"{loc}: {msg}" if loc else msg
    return JSONResponse(status_code=422, content={"detail": detail, "code": "validation_error", "errors": errs})


@app.exception_handler(SQLAlchemyError)
async def db_exception_handler(_request: Request, exc: SQLAlchemyError):
    logger.error("Database failure: %s", type(exc).__name__)
    return JSONResponse(
        status_code=503,
        content={"detail": "Database service is temporarily unavailable. Check DATABASE_URL and try again.", "code": "database_unavailable"},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception):
    logger.error("Unhandled server error: %s", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected internal error occurred.", "code": "internal_error"},
    )


app.include_router(store.router)
auth = [Depends(store.current_user)]


@app.get("/api/health")
def health():
    db_ok = True
    try:
        with store.engine.connect() as db:
            db.execute(sql_text("SELECT 1"))
    except SQLAlchemyError:
        db_ok = False
    gemini = ai.get_gemini_status()
    return {
        "ok": db_ok,
        "status": "healthy" if (db_ok and gemini["configured"]) else ("degraded" if not db_ok else "unconfigured_ai"),
        "database": "connected" if db_ok else "unavailable",
        "gemini": gemini,
        "mode": gemini["mode"],
        "demo": not gemini["configured"],
        "demo_available": True,
        "model": gemini["model"],
        "sample_request": ai.SAMPLE_REQUEST,
        "sample_reply": ai.SAMPLE_REPLY,
        "project_types": ["website", "mobile_app", "ecommerce", "ai_ml", "saas", "api", "other"],
    }


@app.post("/api/health/gemini", dependencies=auth)
def health_gemini():
    try:
        return ai.test_gemini_connection()
    except ai.AIError as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": str(exc), "code": exc.code, "connected": False})


@app.post("/api/analyse", dependencies=auth)
def analyse(body: AnalyseIn):
    try:
        result = ai.analyse(body.text, body.project_type_hint, use_demo=body.use_demo)
    except ai.AIError as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": str(exc), "code": exc.code})
    bundle = logic.build_analysis_bundle(result, body.text)
    return bundle


@app.post("/api/reply", dependencies=auth)
def reply(body: ReplyIn):
    try:
        result = ai.read_reply(body.reply, body.items, use_demo=body.use_demo)
    except ai.AIError as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": str(exc), "code": exc.code})
    return logic.apply_reply(result, body.items, body.reply, body.reply_index, auto_apply=body.auto_apply)


class BriefPreviewIn(BaseModel):
    name: str = Field(default="Untitled Project", max_length=120)
    project_type: str = Field(default="other", max_length=32)
    text: str = Field(default="", max_length=4000)
    items: list[Item] = Field(default_factory=list, max_length=150)
    overview: str = Field(default="", max_length=2000)
    objectives: list[str] = Field(default_factory=list, max_length=30)
    contradictions: list[dict] = Field(default_factory=list, max_length=50)
    pending_conflicts: list[dict] = Field(default_factory=list, max_length=50)
    overall_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_explanation: str = Field(default="", max_length=1000)


@app.post("/api/brief", dependencies=auth)
def preview_brief(body: BriefPreviewIn):
    structured = build_structured_brief(
        name=body.name,
        project_type=body.project_type,
        text=body.text,
        items=body.items,
        overview=body.overview,
        objectives=body.objectives,
        contradictions=body.contradictions,
        pending_conflicts=body.pending_conflicts,
        confidence=body.overall_confidence,
        confidence_explanation=body.confidence_explanation,
    )
    return {"structured": structured, "text": format_brief_text(structured)}
