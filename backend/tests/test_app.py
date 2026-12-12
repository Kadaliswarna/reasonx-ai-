import csv
import io
import json
import os
import sys
import types as pytypes
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "sqlite:///test.db")
os.environ["DISABLE_RATE_LIMIT"] = "1"

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

import ai
import logic
import store
from main import app
from models import AIAnalysis, AIReply, Item

client = TestClient(app)


def account(name="Test User"):
    email = f"{uuid.uuid4().hex}@x.com"
    body = {"email": email, "password": "password123", "name": name}
    r = client.post("/api/register", json=body)
    assert r.status_code == 200
    assert client.post("/api/login", json={"email": email, "password": "wrongpass1"}).status_code == 401
    login_res = client.post("/api/login", json={"email": email, "password": "password123"})
    assert login_res.status_code == 200
    return {"Authorization": "Bearer " + login_res.json()["token"]}, email


client.headers.update(account()[0])


# --- Existing Core Tests (Preserved) ---

def test_projects_are_private_editable_and_exportable():
    body = {"name": "Bakery", "data": {"brief": "Delivery ₹40"}}
    url = f"/api/projects/{client.post('/api/projects', json=body).json()['id']}"
    other, _ = account()
    assert client.get("/api/projects", headers=other).json() == []
    assert client.delete(url, headers=other).status_code == 404
    assert client.put(url, json={**body, "name": "Cafe"}).json()["name"] == "Cafe"
    assert client.get(url + "/export/pdf").content.startswith(b"%PDF")
    assert client.get(url + "/export/docx").content.startswith(b"PK")
    assert client.delete(url).status_code == 200
    assert client.post("/api/logout", headers=other).status_code == 200
    assert client.get("/api/projects", headers=other).status_code == 401


def brief(text, items, kind="other"):
    return logic.build_brief(AIAnalysis(project_type=kind, items=items), text)


def test_invented_quote_cannot_be_confirmed():
    [item] = brief("I need a website", [dict(point="Needs login", status="confirmed", quote="user login")])
    assert item.status == "unclear" and item.quote is None


def test_quote_must_match_whole_words():
    assert logic.find_quote("I need a carpet", "car") is None


def test_quote_ignores_case_spacing_and_curly_quotes():
    assert logic.find_quote("Baker’s  Website please", "baker's website")


def test_offsets_work_after_emoji():
    assert logic.find_quote("🎂 cake shop", "cake") == (3, 7)


def test_vague_word_is_not_confirmed():
    [item] = brief("Make a modern site", [dict(point="Modern design", status="confirmed", quote="modern")])
    assert item.status == "unclear" and item.question


def test_checklist_adds_omissions():
    points = [i.point for i in brief("Build a website", [], "website")]
    assert "Pages needed" in points and "Budget" in points


def test_unverified_reply_is_not_applied():
    update = AIReply(updates=[dict(point="Budget is high", quote="big budget", relation="new")])
    out = logic.apply_reply(update, [], "No change", 1)
    assert out["items"] == [] and out["rejected"] == ["Budget is high"]


def test_confirmed_point_is_never_silently_replaced():
    old = Item(id="a", point="Delivery is free", status="confirmed", quote="free delivery")
    update = AIReply(updates=[dict(item_id="a", point="Delivery costs 40", quote="Rs 40", relation="answers")])
    out = logic.apply_reply(update, [old], "Charge Rs 40", 1)
    assert out["items"][0].point == "Delivery is free" and len(out["conflicts"]) == 1


def test_demo_flow_end_to_end(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    first = client.post("/api/analyse", json={"text": ai.SAMPLE_REQUEST, "use_demo": True}).json()
    second = client.post("/api/reply", json={
        "reply": ai.SAMPLE_REPLY, "reply_index": 1, "items": first["items"], "use_demo": True}).json()
    assert len(second["conflicts"]) == 1 and len(second["changes"]) == 2 and not second["rejected"]


def test_demo_mode_refuses_other_text(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert client.post("/api/analyse", json={"text": "Build me an online shop", "use_demo": True}).status_code == 502


def test_missing_or_placeholder_api_key_refuses_normal_analysis(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    res = client.post("/api/analyse", json={"text": ai.SAMPLE_REQUEST})
    assert res.status_code == 503
    assert res.json()["code"] == "ai_not_configured"

    monkeypatch.setenv("GEMINI_API_KEY", "YOUR_ACTUAL_API_KEY")
    res2 = client.post("/api/analyse", json={"text": "Build me a SaaS platform"})
    assert res2.status_code == 503
    assert res2.json()["code"] == "ai_not_configured"

    h = client.get("/api/health").json()
    assert h["gemini"]["configured"] is False
    assert h["gemini"]["status"] == "placeholder_key"
    assert "YOUR_ACTUAL_API_KEY" not in json.dumps(h)


def test_input_limit():
    assert client.post("/api/analyse", json={"text": "x" * 4001}).status_code == 422


# --- Phase 2: Complete Authentication, Sessions, Password Reset, Isolation ---

def test_auth_duplicate_register_sessions_and_password_reset():
    hdrs, email = account("Alice")
    # Duplicate registration blocked
    dup = client.post("/api/register", json={"email": email, "password": "password123"})
    assert dup.status_code == 409

    # Invalid email & short password rejected
    assert client.post("/api/register", json={"email": "not-an-email", "password": "password123"}).status_code == 422
    assert client.post("/api/register", json={"email": f"{uuid.uuid4().hex}@x.com", "password": "short"}).status_code == 422

    # Me & sessions
    me = client.get("/api/auth/me", headers=hdrs)
    assert me.status_code == 200 and me.json()["email"] == email
    sessions = client.get("/api/auth/sessions", headers=hdrs).json()
    assert len(sessions) >= 1 and any(s["is_current"] for s in sessions)

    # Second login creates second session; revoke-all revokes the other
    second_tok = client.post("/api/login", json={"email": email, "password": "password123"}).json()["token"]
    second_hdr = {"Authorization": f"Bearer {second_tok}"}
    assert client.get("/api/auth/me", headers=second_hdr).status_code == 200
    client.post("/api/auth/revoke-all?include_current=false", headers=hdrs)
    assert client.get("/api/auth/me", headers=second_hdr).status_code == 401
    assert client.get("/api/auth/me", headers=hdrs).status_code == 200

    # Forgot & reset password
    forgot = client.post("/api/auth/forgot-password", json={"email": email})
    assert forgot.status_code == 200
    reset_tok = forgot.json()["dev_reset_token"]
    reset = client.post("/api/auth/reset-password", json={"token": reset_tok, "new_password": "newpassword99"})
    assert reset.status_code == 200

    # Old session revoked after reset, old password rejected, new password works
    assert client.get("/api/auth/me", headers=hdrs).status_code == 401
    assert client.post("/api/login", json={"email": email, "password": "password123"}).status_code == 401
    new_hdr = {"Authorization": "Bearer " + client.post("/api/login", json={"email": email, "password": "newpassword99"}).json()["token"]}
    assert client.get("/api/auth/me", headers=new_hdr).status_code == 200

    # Unauthorized requests without token
    anon = TestClient(app)
    assert anon.get("/api/projects").status_code == 401
    assert anon.get("/api/dashboard").status_code == 401
    assert anon.post("/api/analyse", json={"text": "Build an app with login"}).status_code == 401


def test_expired_session_rejected():
    hdrs, _ = account()
    tok_hash = store.digest(hdrs["Authorization"].removeprefix("Bearer "))
    with store.engine.begin() as db:
        db.execute(store.update(store.sessions).where(store.sessions.c.token == tok_hash).values(expires=1.0))
    res = client.get("/api/projects", headers=hdrs)
    assert res.status_code == 401


# --- Phase 3 & 4: Custom Request Analysis (Mocked Gemini), Contradictions, Staged Replies ---

def _install_fake_gemini(monkeypatch, analysis_json: str, reply_json: str | None = None):
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key")

    class FakeModels:
        def generate_content(self, model, contents, config):
            schema = config.response_schema
            txt = analysis_json if schema is AIAnalysis else reply_json
            return pytypes.SimpleNamespace(text=txt)

    class FakeClient:
        def __init__(self, api_key=None, http_options=None):
            self.models = FakeModels()

    import google.genai as genai
    monkeypatch.setattr(genai, "Client", FakeClient)


def test_custom_request_analysis_ecommerce_and_staged_reply(monkeypatch):
    req_text = (
        "I want an attractive shopping website with login, payment and delivery. "
        "It should be fast and ready soon. Free delivery for all orders, with a delivery fee of Rs 50."
    )
    analysis_payload = json.dumps({
        "project_type": "ecommerce",
        "overview": "E-commerce shopping website with login, payment, and delivery.",
        "objectives": ["Launch online store with user login and checkout"],
        "overall_confidence": 0.9,
        "confidence_explanation": "Features are quoted, though attractive/fast/soon are vague.",
        "contradictions": [{
            "description": "Free delivery vs Rs 50 delivery fee",
            "quote_a": "Free delivery",
            "quote_b": "delivery fee of Rs 50",
            "question": "Is delivery free or does a Rs 50 fee apply?",
        }],
        "items": [
            {"point": "User login", "status": "confirmed", "category": "functional", "quote": "login", "confidence": 0.95},
            {"point": "Payment support", "status": "confirmed", "category": "functional", "quote": "payment", "confidence": 0.9},
            {"point": "Attractive design", "status": "confirmed", "category": "non_functional", "quote": "attractive", "confidence": 0.9},
            {"point": "Free delivery", "status": "confirmed", "category": "business", "quote": "Free delivery", "confidence": 0.9},
            {"point": "Delivery fee of Rs 50", "status": "confirmed", "category": "business", "quote": "delivery fee of Rs 50", "confidence": 0.9},
            {"point": "Hallucinated feature", "status": "confirmed", "category": "functional", "quote": "blockchain loyalty", "confidence": 0.9},
        ],
    })
    reply_text = "Use Razorpay for payments. Launch deadline is 20 March. Charge Rs 50 delivery fee."
    reply_payload = json.dumps({
        "summary": "Specifies Razorpay gateway, 20 March deadline, and confirms Rs 50 delivery fee.",
        "updates": [
            {"item_id": None, "point": "Razorpay payment gateway", "quote": "Use Razorpay for payments", "relation": "new", "category": "technical"},
            {"item_id": "REPLACE_DEADLINE", "point": "Launch by 20 March", "quote": "20 March", "relation": "answers", "category": "constraint"},
            {"item_id": "REPLACE_DELIVERY", "point": "Charge Rs 50 delivery fee", "quote": "Charge Rs 50 delivery fee", "relation": "conflicts", "category": "business"},
            {"item_id": None, "point": "Invented SLA", "quote": "99.99% uptime", "relation": "new", "category": "non_functional"},
        ],
    })

    _install_fake_gemini(monkeypatch, analysis_payload, reply_payload)

    res = client.post("/api/analyse", json={"text": req_text})
    assert res.status_code == 200
    data = res.json()
    assert data["project_type"] == "ecommerce"
    assert bool(data["suggested_name"].strip())
    assert data["overall_confidence"] <= 0.5  # capped due to contradiction
    assert len(data["contradictions"]) >= 1

    items = data["items"]
    by_point = {i["point"]: i for i in items}
    # Vague "attractive" cannot remain confirmed
    assert by_point["Attractive design"]["status"] == "unclear"
    # Invented quote demoted
    assert by_point["Hallucinated feature"]["status"] == "unclear"
    assert by_point["Hallucinated feature"]["quote"] is None
    # Vague words "fast" & "soon" flagged automatically
    assert any("fast" in i["point"].lower() and i["status"] == "unclear" for i in items)
    assert any("soon" in i["point"].lower() and i["status"] == "unclear" for i in items)
    # E-commerce checklist adds missing items like Budget / Security
    assert any(i["status"] == "missing" and i["origin"] == "checklist" for i in items)

    # Staged reply (auto_apply=False) does not overwrite brief until user approves
    deadline_item = next(i for i in items if "soon" in i["point"].lower())
    free_deliv_item = next(i for i in items if "free delivery" in i["point"].lower())
    patched_reply = reply_payload.replace("REPLACE_DEADLINE", deadline_item["id"]).replace("REPLACE_DELIVERY", free_deliv_item["id"])
    _install_fake_gemini(monkeypatch, analysis_payload, patched_reply)

    rep = client.post("/api/reply", json={"reply": reply_text, "reply_index": 1, "items": items, "auto_apply": False})
    assert rep.status_code == 200
    rep_data = rep.json()
    assert len(rep_data["proposed_changes"]) == 2
    assert len(rep_data["conflicts"]) == 1
    assert rep_data["rejected"] == ["Invented SLA"]
    assert rep_data["items"] == items  # untouched before approval


# --- Phase 5, 6, 7, 8, 9: Requirements CRUD, Project Reopen/Search/History, Dashboard, Brief, Exports, Share ---

def test_full_project_lifecycle_requirements_dashboard_brief_and_exports(monkeypatch):
    user_a, _ = account("User A")
    user_b, _ = account("User B")

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    analysed = client.post("/api/analyse", json={"text": ai.SAMPLE_REQUEST, "use_demo": True}, headers=user_a).json()

    create_body = {
        "name": "Bakery Storefront",
        "data": {
            "text": ai.SAMPLE_REQUEST,
            "project_type": analysed["project_type"],
            "overview": analysed["overview"],
            "objectives": analysed["objectives"],
            "overall_confidence": analysed["overall_confidence"],
            "confidence_explanation": analysed["confidence_explanation"],
            "contradictions": analysed["contradictions"],
            "sources": [ai.SAMPLE_REQUEST],
            "items": analysed["items"],
            "conversation_history": [{"reply_index": 0, "message": ai.SAMPLE_REQUEST, "summary": "Initial analysis"}],
        },
    }
    created = client.post("/api/projects", json=create_body, headers=user_a)
    assert created.status_code == 200
    proj = created.json()
    pid = proj["id"]
    assert proj["status"] == "analysed"
    assert len(proj["versions"]) == 1
    assert "1. Project Overview" in proj["data"]["brief"]
    assert "12. Assumptions & Gaps Requiring Client Approval" in proj["data"]["brief"]

    # Manual requirement CRUD directly via API
    added = client.post(
        f"/api/projects/{pid}/requirements",
        json={"point": "Daily order summary email", "status": "confirmed", "category": "functional", "notes": "Send at 8pm"},
        headers=user_a,
    )
    assert added.status_code == 200
    req_id = added.json()["id"]

    patched = client.put(
        f"/api/projects/{pid}/requirements/{req_id}",
        json={"point": "Daily order summary PDF email", "status": "resolved", "notes": "Updated spec"},
        headers=user_a,
    )
    assert patched.status_code == 200 and patched.json()["status"] == "resolved"
    assert len(patched.json()["history"]) >= 2

    deleted = client.delete(f"/api/projects/{pid}/requirements/{req_id}", headers=user_a)
    assert deleted.status_code == 200

    # Reopen project & check version history
    reopened = client.get(f"/api/projects/{pid}", headers=user_a).json()
    assert reopened["data"]["text"] == ai.SAMPLE_REQUEST
    assert len(reopened["versions"]) >= 3

    # Search & filter projects
    assert len(client.get("/api/projects?q=Bakery", headers=user_a).json()) == 1
    assert len(client.get("/api/projects?q=Nonexistent", headers=user_a).json()) == 0
    assert len(client.get("/api/projects?project_type=website", headers=user_a).json()) == 1

    # Dashboard metrics are isolated per user
    dash_a = client.get("/api/dashboard", headers=user_a).json()
    dash_b = client.get("/api/dashboard", headers=user_b).json()
    assert dash_a["total_projects"] == 1
    assert dash_a["analysed_projects"] == 1
    assert dash_a["confirmed_requirements"] >= 3
    assert dash_a["missing_requirements"] >= 1
    assert dash_b["total_projects"] == 0

    # Exports: PDF, DOCX, CSV, JSON, MD
    pdf_res = client.get(f"/api/projects/{pid}/export/pdf", headers=user_a)
    assert pdf_res.status_code == 200 and pdf_res.content.startswith(b"%PDF")
    docx_res = client.get(f"/api/projects/{pid}/export/docx", headers=user_a)
    assert docx_res.status_code == 200 and docx_res.content.startswith(b"PK")
    csv_res = client.get(f"/api/projects/{pid}/export/csv", headers=user_a)
    assert csv_res.status_code == 200
    rows = list(csv.reader(io.StringIO(csv_res.content.decode("utf-8-sig"))))
    assert rows[0][0] == "ID" and len(rows) > 1
    json_res = client.get(f"/api/projects/{pid}/export/json", headers=user_a)
    assert json_res.status_code == 200 and json_res.json()["project_id"] == pid
    md_res = client.get(f"/api/projects/{pid}/export/md", headers=user_a)
    assert md_res.status_code == 200 and b"PROJECT BRIEF" in md_res.content

    # Share link creation, public read, and revocation
    share_tok = client.post(f"/api/projects/{pid}/share", json={}, headers=user_a).json()["share_token"]
    assert client.get(f"/api/shared/{share_tok}").json()["name"] == "Bakery Storefront"
    assert client.post(f"/api/projects/{pid}/share", json={}, headers=user_b).status_code == 404
    client.delete(f"/api/projects/{pid}/share", headers=user_a)
    assert client.get(f"/api/shared/{share_tok}").status_code == 404

    # History endpoint
    hist = client.get(f"/api/projects/{pid}/history", headers=user_a).json()
    assert len(hist["versions"]) >= 3 and len(hist["messages"]) == 1

    # Delete project
    assert client.delete(f"/api/projects/{pid}", headers=user_a).status_code == 200
    assert client.get(f"/api/projects/{pid}", headers=user_a).status_code == 404


# --- Phase 12 (#27 & #28): Unavailable Gemini API & Database Connection Failure ---

def test_unavailable_gemini_api_returns_502(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key")
    monkeypatch.setenv("GEMINI_RETRY_BACKOFF_SECONDS", "0")

    class BrokenModels:
        def generate_content(self, **_kwargs):
            raise TimeoutError("deadline exceeded")

    class BrokenClient:
        def __init__(self, **_kwargs):
            self.models = BrokenModels()

    import google.genai as genai
    monkeypatch.setattr(genai, "Client", BrokenClient)

    res = client.post("/api/analyse", json={"text": "Build me an API for inventory tracking"})
    assert res.status_code == 502
    assert res.json()["code"] == "ai_timeout"
    assert "timed out" in res.json()["detail"].lower()


def test_gemini_invalid_key_quota_and_retry_recovery(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key")
    monkeypatch.setenv("GEMINI_RETRY_BACKOFF_SECONDS", "0")
    import google.genai as genai

    # 1. Invalid key -> 502 ai_invalid_key (not retried)
    attempts = {"count": 0}

    class InvalidKeyModels:
        def generate_content(self, **_kwargs):
            attempts["count"] += 1
            raise Exception("403 PERMISSION_DENIED: API_KEY_INVALID")

    monkeypatch.setattr(genai, "Client", lambda **_kw: pytypes.SimpleNamespace(models=InvalidKeyModels()))
    r_bad = client.post("/api/analyse", json={"text": "Build a CRM web app"})
    assert r_bad.status_code == 502
    assert r_bad.json()["code"] == "ai_invalid_key"
    assert attempts["count"] == 1

    # 2. Quota limit -> 429 ai_quota_exceeded (not retried)
    attempts["count"] = 0

    class QuotaModels:
        def generate_content(self, **_kwargs):
            attempts["count"] += 1
            raise Exception("429 RESOURCE_EXHAUSTED: Quota exceeded")

    monkeypatch.setattr(genai, "Client", lambda **_kw: pytypes.SimpleNamespace(models=QuotaModels()))
    r_quota = client.post("/api/analyse", json={"text": "Build a CRM web app"})
    assert r_quota.status_code == 429
    assert r_quota.json()["code"] == "ai_quota_exceeded"
    assert attempts["count"] == 1

    # 3. Transient 503 followed by valid structured response -> succeeds via retry
    attempts["count"] = 0
    valid_json = json.dumps({
        "project_type": "saas",
        "overview": "CRM SaaS app",
        "objectives": ["Manage leads"],
        "overall_confidence": 0.8,
        "confidence_explanation": "Clear scope",
        "contradictions": [],
        "items": [{"point": "CRM SaaS", "status": "confirmed", "category": "functional", "quote": "CRM"}],
    })

    class FlakyModels:
        def generate_content(self, **_kwargs):
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise Exception("503 UNAVAILABLE temporarily")
            return pytypes.SimpleNamespace(text=valid_json)

    monkeypatch.setattr(genai, "Client", lambda **_kw: pytypes.SimpleNamespace(models=FlakyModels()))
    r_ok = client.post("/api/analyse", json={"text": "Build a CRM SaaS web app"})
    assert r_ok.status_code == 200
    assert attempts["count"] == 2
    assert r_ok.json()["project_type"] == "saas"

    # 4. Safe Gemini connectivity check endpoint does not expose key
    class PingModels:
        def generate_content(self, **_kwargs):
            return pytypes.SimpleNamespace(text="OK")

    monkeypatch.setattr(genai, "Client", lambda **_kw: pytypes.SimpleNamespace(models=PingModels()))
    ping = client.post("/api/health/gemini")
    assert ping.status_code == 200
    assert ping.json()["connected"] is True
    assert "test-fake-key" not in json.dumps(ping.json())


def test_database_failure_returns_503(monkeypatch):
    class BrokenEngine:
        def connect(self):
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

        def begin(self):
            raise OperationalError("BEGIN", {}, Exception("connection refused"))

    monkeypatch.setattr(store, "engine", BrokenEngine())
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["ok"] is False
    assert health.json()["database"] == "unavailable"

    proj_res = client.get("/api/projects")
    assert proj_res.status_code == 503
    assert "unavailable" in proj_res.json()["detail"].lower()


def test_all_seven_project_types_have_tailored_checklists():
    for ptype in ("website", "mobile_app", "ecommerce", "ai_ml", "saas", "api", "other"):
        bundle = logic.build_analysis_bundle(AIAnalysis(project_type=ptype, items=[]), "Build a software system")
        assert bundle["project_type"] == ptype
        missing_points = [i.point for i in bundle["items"] if i.status == "missing"]
        assert len(missing_points) >= 6


def test_payload_size_limit_returns_413():
    res = client.post(
        "/api/projects",
        content=b"x" * (600 * 1024),
        headers={"Content-Type": "application/json"},
    )
    assert res.status_code == 413


def test_login_edge_cases_cors_and_production_reset_hiding(monkeypatch):
    # Whitespace/uppercase normalization on register & login, wrong/unregistered login -> 401
    raw_email = f"  Alice.{uuid.uuid4().hex[:8]}@Example.com  "
    reg = client.post("/api/register", json={"email": raw_email, "password": "password123", "name": "Alice"})
    assert reg.status_code == 200
    assert reg.json()["user"]["email"] == raw_email.strip().lower()

    # Duplicate email with different casing still rejected (409)
    assert client.post("/api/register", json={"email": raw_email.strip().upper(), "password": "password123"}).status_code == 409

    # Wrong password (including short password) and unregistered email -> 401
    assert client.post("/api/login", json={"email": raw_email, "password": "bad"}).status_code == 401
    assert client.post("/api/login", json={"email": "nobody@example.com", "password": "password123"}).status_code == 401

    # Production mode hides dev_reset_token in /api/auth/forgot-password
    monkeypatch.setenv("ENVIRONMENT", "production")
    prod_forgot = client.post("/api/auth/forgot-password", json={"email": raw_email})
    assert prod_forgot.status_code == 200
    assert "dev_reset_token" not in prod_forgot.json()

    # CORS preflight works for allowed origin
    cors_res = client.options(
        "/api/login",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type,Authorization",
        },
    )
    assert cors_res.status_code == 200
    assert cors_res.headers.get("access-control-allow-origin") == "http://localhost:5173"
