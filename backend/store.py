"""Database, schema migrations, accounts, sessions, saved projects, and exports."""
import hashlib
import hmac
import logging
import os
import re
import secrets
import smtplib
import time
from email.message import EmailMessage
from typing import Any, Optional

from dotenv import load_dotenv
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import (
    JSON,
    Column,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    event,
    insert,
    inspect,
    select,
    text as sql_text,
    update,
)
from sqlalchemy.exc import IntegrityError

from brief import build_structured_brief, format_brief_text
from exports import export_csv, export_docx, export_json_bundle, export_markdown, export_pdf
from models import Item, normalize_project_type

load_dotenv()
logger = logging.getLogger("reasonx.store")

_DEFAULT_SQLITE = "sqlite:///" + os.path.join(os.path.dirname(os.path.abspath(__file__)), "reasonx.db").replace("\\", "/")
url = (os.getenv("DATABASE_URL") or "").strip() or _DEFAULT_SQLITE
for old in ("postgres://", "postgresql://"):
    if url.startswith(old):
        url = "postgresql+psycopg://" + url[len(old):]

if url.startswith("sqlite") and (os.getenv("RENDER") or os.getenv("ENVIRONMENT", "").lower() == "production"):
    logger.warning("Running in production without PostgreSQL DATABASE_URL; using local SQLite is not recommended for persistent multi-deploy storage.")

connect_args = {"check_same_thread": False, "timeout": 30} if url.startswith("sqlite") else {}
engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)

if url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

meta = MetaData()

users = Table(
    "users", meta,
    Column("id", Integer, primary_key=True),
    Column("email", String(254), unique=True, nullable=False),
    Column("name", String(120), default=""),
    Column("password", String, nullable=False),
    Column("created_at", Float, default=0.0),
)

sessions = Table(
    "sessions", meta,
    Column("token", String(64), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("expires", Float, nullable=False),
    Column("created_at", Float, default=0.0),
    Column("last_used_at", Float, default=0.0),
    Column("user_agent", String(255), default=""),
)

password_resets = Table(
    "password_resets", meta,
    Column("token_hash", String(64), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("expires", Float, nullable=False),
    Column("used", Integer, default=0),
    Column("created_at", Float, default=0.0),
)

projects = Table(
    "projects", meta,
    Column("id", Integer, primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("name", String(120), nullable=False),
    Column("project_type", String(32), default="other"),
    Column("status", String(32), default="draft"),
    Column("share_token", String(64), nullable=True, unique=True),
    Column("data", JSON),
    Column("created_at", Float, default=0.0),
    Column("updated", Float, default=0.0),
)

requirements_tbl = Table(
    "requirements", meta,
    Column("id", Integer, primary_key=True),
    Column("project_id", ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("item_id", String(64), nullable=False, index=True),
    Column("point", Text, nullable=False),
    Column("status", String(32), nullable=False),
    Column("category", String(32), default="functional"),
    Column("impact", String(32), nullable=True),
    Column("quote", Text, nullable=True),
    Column("source_index", Integer, default=0),
    Column("origin", String(32), default="ai"),
    Column("confidence", Float, nullable=True),
    Column("confidence_reason", Text, nullable=True),
    Column("question", Text, nullable=True),
    Column("notes", Text, nullable=True),
    Column("resolved", Integer, default=0),
    Column("history", JSON),
    Column("updated_at", Float, default=0.0),
)

client_messages = Table(
    "client_messages", meta,
    Column("id", Integer, primary_key=True),
    Column("project_id", ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("message_index", Integer, nullable=False),
    Column("content", Text, nullable=False),
    Column("analysis_summary", JSON, nullable=True),
    Column("created_at", Float, default=0.0),
)

brief_versions = Table(
    "brief_versions", meta,
    Column("id", Integer, primary_key=True),
    Column("project_id", ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("version_number", Integer, nullable=False),
    Column("summary", String(255), default=""),
    Column("brief_json", JSON),
    Column("brief_text", Text, default=""),
    Column("created_at", Float, default=0.0),
)


def migrate_schema() -> None:
    """Create missing tables and safely add new columns to existing tables."""
    meta.create_all(engine)
    inspector = inspect(engine)
    migrations = {
        "users": [
            ("name", "VARCHAR(120) DEFAULT ''"),
            ("created_at", "FLOAT DEFAULT 0"),
        ],
        "sessions": [
            ("created_at", "FLOAT DEFAULT 0"),
            ("last_used_at", "FLOAT DEFAULT 0"),
            ("user_agent", "VARCHAR(255) DEFAULT ''"),
        ],
        "projects": [
            ("project_type", "VARCHAR(32) DEFAULT 'other'"),
            ("status", "VARCHAR(32) DEFAULT 'draft'"),
            ("share_token", "VARCHAR(64)"),
            ("created_at", "FLOAT DEFAULT 0"),
        ],
    }
    with engine.begin() as db:
        for table_name, cols in migrations.items():
            if not inspector.has_table(table_name):
                continue
            existing = {c["name"] for c in inspector.get_columns(table_name)}
            for col_name, col_ddl in cols:
                if col_name not in existing:
                    db.execute(sql_text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl}"))


migrate_schema()

router = APIRouter(prefix="/api")

digest = lambda s: hashlib.sha256(s.encode()).hexdigest()
scrypt = lambda pw, salt: hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()


def _session_ttl() -> int:
    hours = max(1, int(os.getenv("SESSION_TTL_HOURS", "168")))
    return hours * 3600


def _extract_bearer(authorization: str) -> str:
    if not authorization:
        return ""
    parts = authorization.strip().split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return authorization.strip()


def _verify_password(plain: str, stored_hash: str) -> bool:
    if not stored_hash or ":" not in stored_hash:
        return False
    try:
        salt, saved = stored_hash.split(":", 1)
        return hmac.compare_digest(saved, scrypt(plain, salt))
    except Exception:
        return False


def _clean_email(v: Any) -> Any:
    return v.strip().lower() if isinstance(v, str) else v


class RegisterIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(default="", max_length=120)

    @field_validator("email", mode="before")
    @classmethod
    def _norm_email(cls, v: Any) -> Any:
        return _clean_email(v)

    @field_validator("password")
    @classmethod
    def _validate_pw(cls, v: str) -> str:
        if not v.strip() or len(v) < 8:
            raise ValueError("Password must be at least 8 characters.")
        return v


class Login(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def _norm_email(cls, v: Any) -> Any:
        return _clean_email(v)


class ForgotPasswordIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)

    @field_validator("email", mode="before")
    @classmethod
    def _norm_email(cls, v: Any) -> Any:
        return _clean_email(v)


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _validate_pw(cls, v: str) -> str:
        if not v.strip() or len(v) < 8:
            raise ValueError("Password must be at least 8 characters.")
        return v


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _validate_pw(cls, v: str) -> str:
        if not v.strip() or len(v) < 8:
            raise ValueError("Password must be at least 8 characters.")
        return v


def start(db, user_id: int, user_agent: str = "") -> dict:
    now = time.time()
    token = secrets.token_urlsafe(32)
    expires = now + _session_ttl()
    db.execute(insert(sessions).values(
        token=digest(token),
        user_id=user_id,
        expires=expires,
        created_at=now,
        last_used_at=now,
        user_agent=(user_agent or "")[:255],
    ))
    u = db.execute(select(users.c.id, users.c.email, users.c.name).where(users.c.id == user_id)).first()
    return {
        "token": token,
        "expires": expires,
        "user": {"id": u.id, "email": u.email, "name": u.name or ""} if u else None,
    }


@router.post("/register")
def register(body: RegisterIn, request: Request):
    salt = secrets.token_hex(16)
    now = time.time()
    ua = request.headers.get("user-agent", "")
    try:
        with engine.begin() as db:
            row = db.execute(insert(users).values(
                email=body.email.strip().lower(),
                name=body.name.strip(),
                password=f"{salt}:{scrypt(body.password, salt)}",
                created_at=now,
            ))
            return start(db, row.inserted_primary_key[0], ua)
    except IntegrityError:
        raise HTTPException(409, "That email is already registered.")


@router.post("/login")
def login(body: Login, request: Request):
    ua = request.headers.get("user-agent", "")
    with engine.begin() as db:
        u = db.execute(select(users).where(users.c.email == body.email.strip().lower())).first()
        if u and _verify_password(body.password, u.password):
            return start(db, u.id, ua)
    raise HTTPException(401, "Wrong email or password.")


def current_session(authorization: str = Header("")) -> dict:
    raw_token = _extract_bearer(authorization)
    if not raw_token:
        raise HTTPException(401, "Authentication required. Please log in.")
    token_hash = digest(raw_token)
    now = time.time()
    with engine.connect() as db:
        s = db.execute(select(sessions).where(sessions.c.token == token_hash)).first()
    if not s:
        raise HTTPException(401, "Invalid or revoked session. Please log in again.")
    if s.expires < now:
        with engine.begin() as db:
            db.execute(delete(sessions).where(sessions.c.token == token_hash))
        raise HTTPException(401, "Session expired. Please log in again.")
    # Throttle last_used_at writes (at most once per 60s) so concurrent GETs never contend for a write lock
    if now - (s.last_used_at or 0) > 60:
        try:
            with engine.begin() as db:
                db.execute(update(sessions).where(sessions.c.token == token_hash).values(last_used_at=now))
        except Exception:
            pass
    return {"user_id": s.user_id, "token_hash": token_hash, "expires": s.expires}


def current_user(authorization: str = Header("")) -> int:
    return current_session(authorization)["user_id"]


@router.post("/logout")
def logout(authorization: str = Header("")):
    raw_token = _extract_bearer(authorization)
    if raw_token:
        with engine.begin() as db:
            db.execute(delete(sessions).where(sessions.c.token == digest(raw_token)))
    return {"ok": True}


@router.get("/auth/me")
def me(sess: dict = Depends(current_session)):
    with engine.connect() as db:
        u = db.execute(select(users.c.id, users.c.email, users.c.name, users.c.created_at).where(users.c.id == sess["user_id"])).first()
    if not u:
        raise HTTPException(401, "Account not found.")
    return {"id": u.id, "email": u.email, "name": u.name or "", "created_at": u.created_at, "session_expires": sess["expires"]}


@router.get("/auth/sessions")
def list_sessions(sess: dict = Depends(current_session)):
    now = time.time()
    with engine.connect() as db:
        rows = db.execute(
            select(sessions)
            .where((sessions.c.user_id == sess["user_id"]) & (sessions.c.expires > now))
            .order_by(sessions.c.last_used_at.desc())
        ).all()
    return [
        {
            "id": r.token[:12],
            "created_at": r.created_at,
            "last_used_at": r.last_used_at,
            "expires": r.expires,
            "user_agent": r.user_agent or "Browser session",
            "is_current": r.token == sess["token_hash"],
        }
        for r in rows
    ]


@router.delete("/auth/sessions/{prefix}")
def revoke_session(prefix: str, sess: dict = Depends(current_session)):
    with engine.begin() as db:
        rows = db.execute(select(sessions.c.token).where(sessions.c.user_id == sess["user_id"])).all()
        target = next((r.token for r in rows if r.token.startswith(prefix)), None)
        if not target:
            raise HTTPException(404, "Session not found.")
        db.execute(delete(sessions).where(sessions.c.token == target))
    return {"ok": True}


@router.post("/auth/revoke-all")
def revoke_all_sessions(include_current: bool = False, sess: dict = Depends(current_session)):
    with engine.begin() as db:
        stmt = delete(sessions).where(sessions.c.user_id == sess["user_id"])
        if not include_current:
            stmt = stmt.where(sessions.c.token != sess["token_hash"])
        res = db.execute(stmt)
    return {"ok": True, "revoked": res.rowcount or 0}


def _send_reset_email(recipient: str, reset_token: str) -> bool:
    host = (os.getenv("SMTP_HOST") or "").strip()
    if not host:
        return False
    port = int(os.getenv("SMTP_PORT", "587"))
    user = os.getenv("SMTP_USER", "")
    password = os.getenv("SMTP_PASSWORD", "")
    sender = os.getenv("SMTP_FROM", user or "noreply@reasonx.local")
    msg = EmailMessage()
    msg["Subject"] = "reasonX AI Password Reset"
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content(f"Use this single-use token within 15 minutes to reset your password:\n\n{reset_token}\n")
    with smtplib.SMTP(host, port, timeout=10) as server:
        server.starttls()
        if user and password:
            server.login(user, password)
        server.send_message(msg)
    return True


@router.post("/auth/forgot-password")
def forgot_password(body: ForgotPasswordIn):
    email = body.email.strip().lower()
    now = time.time()
    is_prod = bool(os.getenv("RENDER")) or os.getenv("ENVIRONMENT", "").lower() == "production"
    allow_local = (not is_prod) and os.getenv("ALLOW_LOCAL_RESET", "true").lower() == "true"

    with engine.begin() as db:
        u = db.execute(select(users.c.id, users.c.email).where(users.c.email == email)).first()
        if not u:
            return {"ok": True, "message": "If an account exists for that email, reset instructions have been issued."}
        token = secrets.token_urlsafe(24)
        db.execute(delete(password_resets).where(password_resets.c.user_id == u.id))
        db.execute(insert(password_resets).values(
            token_hash=digest(token),
            user_id=u.id,
            expires=now + 900,
            used=0,
            created_at=now,
        ))

    sent = False
    try:
        sent = _send_reset_email(email, token)
    except Exception:
        logger.warning("Failed to send reset email via SMTP")
        sent = False

    resp = {"ok": True, "message": "If an account exists for that email, password reset instructions have been sent."}
    if not sent and allow_local:
        resp["delivery"] = "local_dev"
        resp["dev_reset_token"] = token
        resp["message"] = "SMTP is not configured; local dev single-use reset token generated (expires in 15 minutes)."
    return resp


@router.post("/auth/reset-password")
def reset_password(body: ResetPasswordIn):
    now = time.time()
    token_hash = digest(body.token.strip())
    salt = secrets.token_hex(16)
    new_hash = f"{salt}:{scrypt(body.new_password, salt)}"

    with engine.begin() as db:
        row = db.execute(select(password_resets).where(password_resets.c.token_hash == token_hash)).first()
        if not row or row.used or row.expires < now:
            raise HTTPException(400, "Reset token is invalid or has expired.")
        db.execute(update(users).where(users.c.id == row.user_id).values(password=new_hash))
        db.execute(update(password_resets).where(password_resets.c.token_hash == token_hash).values(used=1))
        db.execute(delete(sessions).where(sessions.c.user_id == row.user_id))
    return {"ok": True, "message": "Password updated. Please log in with your new password."}


@router.post("/auth/change-password")
def change_password(body: ChangePasswordIn, sess: dict = Depends(current_session)):
    with engine.begin() as db:
        u = db.execute(select(users).where(users.c.id == sess["user_id"])).first()
        if not u:
            raise HTTPException(404, "User not found.")
        if not _verify_password(body.current_password, u.password):
            raise HTTPException(401, "Current password is incorrect.")
        new_salt = secrets.token_hex(16)
        db.execute(update(users).where(users.c.id == u.id).values(password=f"{new_salt}:{scrypt(body.new_password, new_salt)}"))
        db.execute(delete(sessions).where((sessions.c.user_id == u.id) & (sessions.c.token != sess["token_hash"])))
    return {"ok": True, "message": "Password updated."}


class Data(BaseModel):
    text: str = Field("", max_length=4000)
    suggested_name: str = Field("", max_length=120)
    project_type: str = Field("other", max_length=32)
    overview: str = Field("", max_length=2000)
    objectives: list[str] = Field(default_factory=list, max_length=30)
    overall_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    confidence_explanation: str = Field("", max_length=1000)
    contradictions: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    sources: list[str] = Field(default_factory=list, max_length=51)
    items: list[Item] | None = Field(None, max_length=150)
    review: dict | None = None
    conversation_history: list[dict[str, Any]] = Field(default_factory=list, max_length=51)
    brief: str = Field("", max_length=120000)


class Project(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    status: Optional[str] = Field(default=None, max_length=32)
    data: Data
    version_note: Optional[str] = Field(default=None, max_length=255)


class RequirementCreateIn(BaseModel):
    point: str = Field(min_length=1, max_length=500)
    status: str = Field(default="unclear", pattern=r"^(confirmed|unclear|missing|resolved|conflicting)$")
    category: str = Field(default="functional", pattern=r"^(functional|non_functional|technical|constraint|business)$")
    impact: Optional[str] = Field(default=None, pattern=r"^(scope|deadline|cost|security|quality)$")
    question: Optional[str] = Field(default=None, max_length=500)
    notes: Optional[str] = Field(default=None, max_length=1000)


class RequirementPatchIn(BaseModel):
    point: Optional[str] = Field(default=None, min_length=1, max_length=500)
    status: Optional[str] = Field(default=None, pattern=r"^(confirmed|unclear|missing|resolved|conflicting)$")
    category: Optional[str] = Field(default=None, pattern=r"^(functional|non_functional|technical|constraint|business)$")
    impact: Optional[str] = Field(default=None, pattern=r"^(scope|deadline|cost|security|quality)$")
    question: Optional[str] = Field(default=None, max_length=500)
    notes: Optional[str] = Field(default=None, max_length=1000)
    resolved: Optional[bool] = None


def _derive_project_status(data: dict, explicit: Optional[str] = None) -> str:
    if explicit in ("draft", "analysed", "in_review", "finalized"):
        return explicit
    items = data.get("items")
    if items is None:
        return "draft"
    conflicts = (data.get("review") or {}).get("conflicts") or []
    pending_changes = (data.get("review") or {}).get("proposed_changes") or []
    has_pending = any(c.get("decision", "pending") == "pending" for c in pending_changes)
    if conflicts or has_pending:
        return "in_review"
    open_items = [i for i in items if i.get("status") in ("unclear", "missing", "conflicting")]
    if not open_items and items:
        return "finalized"
    return "analysed"


def _compute_brief_text(name: str, data: dict) -> str:
    items = data.get("items")
    if not items:
        return data.get("brief") or ""
    structured = build_structured_brief(
        name=name,
        project_type=data.get("project_type") or "other",
        text=data.get("text") or "",
        items=items,
        overview=data.get("overview") or "",
        objectives=data.get("objectives") or [],
        contradictions=data.get("contradictions") or [],
        pending_conflicts=(data.get("review") or {}).get("conflicts") or [],
        confidence=data.get("overall_confidence"),
        confidence_explanation=data.get("confidence_explanation") or "",
    )
    return format_brief_text(structured)


def _sync_child_tables(db, project_id: int, name: str, data: dict, version_note: Optional[str] = None) -> None:
    now = time.time()
    items = data.get("items") or []
    sources = data.get("sources") or ([] if not data.get("text") else [data["text"]])

    db.execute(delete(requirements_tbl).where(requirements_tbl.c.project_id == project_id))
    for item in items:
        db.execute(insert(requirements_tbl).values(
            project_id=project_id,
            item_id=str(item.get("id", "")),
            point=item.get("point", ""),
            status=item.get("status", "unclear"),
            category=item.get("category", "functional"),
            impact=item.get("impact"),
            quote=item.get("quote"),
            source_index=int(item.get("source", 0)),
            origin=item.get("origin", "ai"),
            confidence=item.get("confidence"),
            confidence_reason=item.get("confidence_reason"),
            question=item.get("question"),
            notes=item.get("notes") or item.get("note"),
            resolved=1 if (item.get("resolved") or item.get("status") in ("confirmed", "resolved")) else 0,
            history=item.get("history") or [],
            updated_at=now,
        ))

    db.execute(delete(client_messages).where(client_messages.c.project_id == project_id))
    conv_history = data.get("conversation_history") or []
    conv_by_idx = {c.get("reply_index"): c for c in conv_history if isinstance(c, dict)}
    for idx, msg in enumerate(sources):
        db.execute(insert(client_messages).values(
            project_id=project_id,
            message_index=idx,
            content=msg,
            analysis_summary=conv_by_idx.get(idx),
            created_at=now,
        ))

    brief_txt = data.get("brief") or ""
    if brief_txt or items:
        structured = build_structured_brief(
            name=name,
            project_type=data.get("project_type") or "other",
            text=data.get("text") or "",
            items=items,
            overview=data.get("overview") or "",
            objectives=data.get("objectives") or [],
            contradictions=data.get("contradictions") or [],
            pending_conflicts=(data.get("review") or {}).get("conflicts") or [],
            confidence=data.get("overall_confidence"),
            confidence_explanation=data.get("confidence_explanation") or "",
        )
        latest = db.execute(
            select(brief_versions)
            .where(brief_versions.c.project_id == project_id)
            .order_by(brief_versions.c.version_number.desc())
        ).first()
        if not latest or latest.brief_text != brief_txt:
            next_ver = (latest.version_number + 1) if latest else 1
            db.execute(insert(brief_versions).values(
                project_id=project_id,
                version_number=next_ver,
                summary=version_note or (f"Updated brief v{next_ver}" if next_ver > 1 else "Initial brief snapshot"),
                brief_json=structured,
                brief_text=brief_txt,
                created_at=now,
            ))


def mine(pid: int, uid: int):
    return (projects.c.id == pid) & (projects.c.user_id == uid)


def fetch(pid: int, uid: int) -> dict:
    with engine.connect() as db:
        row = db.execute(select(projects).where(mine(pid, uid))).first()
    if not row:
        raise HTTPException(404, "Project not found.")
    return dict(row._mapping)


@router.get("/dashboard")
def dashboard(uid: int = Depends(current_user)):
    with engine.connect() as db:
        rows = db.execute(
            select(projects).where(projects.c.user_id == uid).order_by(projects.c.updated.desc())
        ).all()

    all_projects = [dict(r._mapping) for r in rows]
    total_projects = len(all_projects)
    analysed_projects = 0
    confirmed = 0
    unclear = 0
    missing = 0
    resolved = 0
    contradictions = 0

    for p in all_projects:
        data = p.get("data") or {}
        items = data.get("items")
        if items is not None:
            analysed_projects += 1
            for item in items:
                st = item.get("status")
                if st == "confirmed":
                    confirmed += 1
                elif st == "resolved":
                    resolved += 1
                elif st == "unclear":
                    unclear += 1
                elif st == "missing":
                    missing += 1
                elif st == "conflicting":
                    contradictions += 1
        review_conflicts = (data.get("review") or {}).get("conflicts") or []
        req_contradictions = [c for c in (data.get("contradictions") or []) if not c.get("resolved")]
        contradictions += len(review_conflicts) + len(req_contradictions)

    return {
        "total_projects": total_projects,
        "analysed_projects": analysed_projects,
        "confirmed_requirements": confirmed + resolved,
        "pending_clarifications": unclear + missing,
        "unclear_requirements": unclear,
        "missing_requirements": missing,
        "resolved_requirements": resolved,
        "unresolved_contradictions": contradictions,
        "recent_projects": all_projects[:6],
    }


@router.get("/projects")
def listing(
    q: str = Query("", max_length=120),
    status: str = Query("all", max_length=32),
    project_type: str = Query("all", max_length=32),
    uid: int = Depends(current_user),
):
    with engine.connect() as db:
        rows = db.execute(select(projects).where(projects.c.user_id == uid).order_by(projects.c.updated.desc())).all()
    out = [dict(r._mapping) for r in rows]
    query = q.strip().lower()
    if query:
        out = [
            p for p in out
            if query in (p.get("name") or "").lower()
            or query in ((p.get("data") or {}).get("text") or "").lower()
        ]
    if status != "all":
        if status == "pending":
            out = [
                p for p in out
                if any(i.get("status") in ("unclear", "missing", "conflicting") for i in ((p.get("data") or {}).get("items") or []))
            ]
        elif status == "clash":
            out = [
                p for p in out
                if ((p.get("data") or {}).get("review") or {}).get("conflicts")
                or any(not c.get("resolved") for c in ((p.get("data") or {}).get("contradictions") or []))
                or any(i.get("status") == "conflicting" for i in ((p.get("data") or {}).get("items") or []))
            ]
        else:
            out = [p for p in out if (p.get("status") or "draft") == status]
    if project_type != "all":
        out = [p for p in out if normalize_project_type((p.get("data") or {}).get("project_type") or p.get("project_type")) == project_type]
    return out


@router.get("/projects/{pid}")
def get_project(pid: int, uid: int = Depends(current_user)):
    p = fetch(pid, uid)
    with engine.connect() as db:
        vers = db.execute(
            select(brief_versions)
            .where(brief_versions.c.project_id == pid)
            .order_by(brief_versions.c.version_number.desc())
        ).all()
    p["versions"] = [dict(v._mapping) for v in vers]
    return p


@router.post("/projects")
def create(body: Project, uid: int = Depends(current_user)):
    now = time.time()
    data_dict = body.data.model_dump()
    ptype = normalize_project_type(data_dict.get("project_type"))
    data_dict["project_type"] = ptype
    if data_dict.get("items") and not data_dict.get("brief"):
        data_dict["brief"] = _compute_brief_text(body.name, data_dict)
    st = _derive_project_status(data_dict, body.status)

    with engine.begin() as db:
        row = db.execute(insert(projects).values(
            user_id=uid,
            name=body.name.strip(),
            project_type=ptype,
            status=st,
            data=data_dict,
            created_at=now,
            updated=now,
        ))
        pid = row.inserted_primary_key[0]
        _sync_child_tables(db, pid, body.name.strip(), data_dict, body.version_note)
    return get_project(pid, uid)


@router.put("/projects/{pid}")
def save(pid: int, body: Project, uid: int = Depends(current_user)):
    existing = fetch(pid, uid)
    now = time.time()
    data_dict = body.data.model_dump()
    ptype = normalize_project_type(data_dict.get("project_type"))
    data_dict["project_type"] = ptype
    if data_dict.get("items"):
        data_dict["brief"] = _compute_brief_text(body.name, data_dict)
    st = _derive_project_status(data_dict, body.status)

    with engine.begin() as db:
        db.execute(
            update(projects)
            .where(mine(pid, uid))
            .values(
                name=body.name.strip(),
                project_type=ptype,
                status=st,
                data=data_dict,
                created_at=existing.get("created_at") or now,
                updated=now,
            )
        )
        _sync_child_tables(db, pid, body.name.strip(), data_dict, body.version_note)
    return get_project(pid, uid)


@router.delete("/projects/{pid}")
def remove(pid: int, uid: int = Depends(current_user)):
    fetch(pid, uid)
    with engine.begin() as db:
        db.execute(delete(projects).where(mine(pid, uid)))
    return {"ok": True}


@router.post("/projects/{pid}/requirements")
def add_requirement(pid: int, body: RequirementCreateIn, uid: int = Depends(current_user)):
    p = fetch(pid, uid)
    data = dict(p.get("data") or {})
    items = list(data.get("items") or [])
    now = time.time()
    new_item = Item(
        id=f"user-{secrets.token_hex(4)}",
        point=body.point.strip(),
        status=body.status,
        category=body.category,
        impact=body.impact,
        question=body.question,
        notes=body.notes,
        source=-1,
        origin="user",
        resolved=body.status in ("confirmed", "resolved"),
        history=[{"timestamp": round(now, 3), "action": "created", "actor": "user", "summary": "Added manually", "before": None, "after": body.point.strip()}],
    ).model_dump()
    items.append(new_item)
    data["items"] = items
    data["brief"] = _compute_brief_text(p["name"], data)
    with engine.begin() as db:
        db.execute(update(projects).where(mine(pid, uid)).values(data=data, status=_derive_project_status(data), updated=now))
        _sync_child_tables(db, pid, p["name"], data, f"Added requirement: {new_item['point'][:40]}")
    return new_item


@router.put("/projects/{pid}/requirements/{item_id}")
def update_requirement(pid: int, item_id: str, body: RequirementPatchIn, uid: int = Depends(current_user)):
    p = fetch(pid, uid)
    data = dict(p.get("data") or {})
    items = list(data.get("items") or [])
    idx = next((i for i, item in enumerate(items) if str(item.get("id")) == item_id), None)
    if idx is None:
        raise HTTPException(404, "Requirement not found.")

    item = dict(items[idx])
    now = time.time()
    changes = []
    if body.point is not None and body.point.strip() != item.get("point"):
        changes.append(f"wording changed from '{item.get('point')}' to '{body.point.strip()}'")
        item["point"] = body.point.strip()
        item["note"] = "Edited by user (original quote preserved for traceability)"
    if body.status is not None and body.status != item.get("status"):
        changes.append(f"status {item.get('status')} -> {body.status}")
        item["status"] = body.status
        item["resolved"] = body.status in ("confirmed", "resolved")
    if body.category is not None:
        item["category"] = body.category
    if body.impact is not None:
        item["impact"] = body.impact
    if body.question is not None:
        item["question"] = body.question
    if body.notes is not None:
        item["notes"] = body.notes
    if body.resolved is not None:
        item["resolved"] = body.resolved
        if body.resolved and item.get("status") not in ("confirmed", "resolved"):
            item["status"] = "resolved"

    hist = list(item.get("history") or [])
    hist.append({
        "timestamp": round(now, 3),
        "action": "updated",
        "actor": "user",
        "summary": "; ".join(changes) if changes else "Updated requirement metadata",
    })
    item["history"] = hist
    items[idx] = item
    data["items"] = items
    data["brief"] = _compute_brief_text(p["name"], data)

    with engine.begin() as db:
        db.execute(update(projects).where(mine(pid, uid)).values(data=data, status=_derive_project_status(data), updated=now))
        _sync_child_tables(db, pid, p["name"], data, f"Updated requirement: {item['point'][:40]}")
    return item


@router.delete("/projects/{pid}/requirements/{item_id}")
def delete_requirement(pid: int, item_id: str, uid: int = Depends(current_user)):
    p = fetch(pid, uid)
    data = dict(p.get("data") or {})
    items = list(data.get("items") or [])
    kept = [i for i in items if str(i.get("id")) != item_id]
    if len(kept) == len(items):
        raise HTTPException(404, "Requirement not found.")
    now = time.time()
    data["items"] = kept
    data["brief"] = _compute_brief_text(p["name"], data)
    with engine.begin() as db:
        db.execute(update(projects).where(mine(pid, uid)).values(data=data, status=_derive_project_status(data), updated=now))
        _sync_child_tables(db, pid, p["name"], data, "Deleted requirement")
    return {"ok": True}


@router.get("/projects/{pid}/history")
def project_history(pid: int, uid: int = Depends(current_user)):
    fetch(pid, uid)
    with engine.connect() as db:
        vers = db.execute(
            select(brief_versions)
            .where(brief_versions.c.project_id == pid)
            .order_by(brief_versions.c.version_number.desc())
        ).all()
        msgs = db.execute(
            select(client_messages)
            .where(client_messages.c.project_id == pid)
            .order_by(client_messages.c.message_index.asc())
        ).all()
    return {
        "versions": [dict(v._mapping) for v in vers],
        "messages": [dict(m._mapping) for m in msgs],
    }


@router.post("/projects/{pid}/share")
def create_share_link(pid: int, uid: int = Depends(current_user)):
    p = fetch(pid, uid)
    token = p.get("share_token") or secrets.token_urlsafe(18)
    with engine.begin() as db:
        db.execute(update(projects).where(mine(pid, uid)).values(share_token=token))
    return {"share_token": token}


@router.delete("/projects/{pid}/share")
def revoke_share_link(pid: int, uid: int = Depends(current_user)):
    fetch(pid, uid)
    with engine.begin() as db:
        db.execute(update(projects).where(mine(pid, uid)).values(share_token=None))
    return {"ok": True}


@router.get("/shared/{share_token}")
def read_shared_project(share_token: str):
    with engine.connect() as db:
        row = db.execute(select(projects).where(projects.c.share_token == share_token)).first()
    if not row:
        raise HTTPException(404, "Shared project summary not found or link has been revoked.")
    p = dict(row._mapping)
    data = p.get("data") or {}
    structured = build_structured_brief(
        name=p["name"],
        project_type=data.get("project_type") or p.get("project_type") or "other",
        text=data.get("text") or "",
        items=data.get("items") or [],
        overview=data.get("overview") or "",
        objectives=data.get("objectives") or [],
        contradictions=data.get("contradictions") or [],
        pending_conflicts=(data.get("review") or {}).get("conflicts") or [],
        confidence=data.get("overall_confidence"),
        confidence_explanation=data.get("confidence_explanation") or "",
    )
    return {
        "name": p["name"],
        "project_type": p.get("project_type") or "other",
        "status": p.get("status") or "draft",
        "updated": p.get("updated"),
        "structured_brief": structured,
        "brief_text": data.get("brief") or format_brief_text(structured),
    }


@router.get("/projects/{pid}/export/{kind}")
def export(pid: int, kind: str, uid: int = Depends(current_user)):
    p = fetch(pid, uid)
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", p["name"]).strip("_") or "project_brief"
    kind = kind.lower()

    if kind == "pdf":
        content = export_pdf(p)
        media = "application/pdf"
    elif kind == "docx":
        content = export_docx(p)
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif kind == "csv":
        content = export_csv(p)
        media = "text/csv; charset=utf-8"
    elif kind == "json":
        content = export_json_bundle(p)
        media = "application/json; charset=utf-8"
    elif kind == "md":
        content = export_markdown(p)
        media = "text/markdown; charset=utf-8"
    else:
        raise HTTPException(404, "Unknown export format.")

    return Response(
        content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{safe_name}.{kind}"'},
    )
