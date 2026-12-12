# reasonX AI

AI-powered requirements engineering platform that converts unstructured client requests into verified, traceable project briefs (**Confirmed**, **Unclear**, **Missing**, **Resolved**, **Conflicting**).

## Project Structure
```
reasonx/
├── backend/
│   ├── ai.py              # Google Gemini integration (with timeout, error handling & isolated demo mode)
│   ├── brief.py           # 12-section structured project brief generator
│   ├── exports.py         # Unicode PDF, DOCX, CSV, JSON, and Markdown exporters
│   ├── logic.py           # Quote verification, vague-term checks, per-type checklists, contradiction & reply rules
│   ├── main.py            # FastAPI app, CORS, request size limits, rate limiter, centralized error handling
│   ├── models.py          # Pydantic schemas and project-type normalization
│   ├── store.py           # SQLAlchemy DB engine, migrations, auth, sessions, projects, history & sharing
│   ├── requirements.txt
│   ├── .env.example
│   └── tests/
│       └── test_app.py    # 20 automated backend tests
└── frontend/
    ├── src/
    │   ├── api.js         # API client with bearer auth & 401 handling
    │   ├── brief.js       # Real-time 12-section structured brief formatter
    │   ├── App.jsx        # Workspace (analysis, requirements CRUD, traceability, conversation, brief & exports)
    │   ├── App.test.jsx   # Vitest + React Testing Library automated UI tests
    │   ├── Shell.jsx      # Auth, password reset, sessions, dashboard, projects, shared viewer & draft recovery
    │   ├── main.jsx
    │   └── styles.css
    ├── index.html
    ├── package.json
    ├── vite.config.js
    └── .env.example
```

## Setup & Run Locally
Requires **Python 3.10+** and **Node 20.19+**.

### 1. Backend
```bash
cd reasonx/backend
pip install -r requirements.txt
cp .env.example .env
# Edit .env and add your GEMINI_API_KEY from Google AI Studio
python -m uvicorn main:app --reload --port 8000
```
- Without `GEMINI_API_KEY`, the backend runs in **Demo Mode** (clearly labelled in the UI; only the built-in sample request and sample reply work).
- Without `DATABASE_URL`, SQLAlchemy automatically initializes a local SQLite database (`reasonx.db`) and runs schema migrations on startup.

### 2. Frontend (second terminal)
```bash
cd reasonx/frontend
npm install
npm run dev
```
Open the URL printed by Vite (typically `http://localhost:5173`).

## Database Setup (PostgreSQL / Supabase)
Set `DATABASE_URL` in `backend/.env`, e.g.:
```
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/DBNAME
```
Tables (`users`, `sessions`, `password_resets`, `projects`, `requirements`, `client_messages`, `brief_versions`) and incremental column migrations run automatically when the FastAPI app starts.

## Tests & Production Build
Backend tests:
```bash
cd reasonx/backend
python -m pytest -v
```
Frontend tests & production build:
```bash
cd reasonx/frontend
npm test
npm run build
```

## Deploy
- **Backend:** Run `uvicorn main:app --host 0.0.0.0 --port $PORT`; set `GEMINI_API_KEY`, `DATABASE_URL`, `ALLOWED_ORIGINS`, and `ALLOW_LOCAL_RESET=false` (configure `SMTP_*` variables for email password resets).
- **Frontend:** Set `VITE_API_URL` to your deployed backend origin, run `npm run build`, and serve `dist/`.
