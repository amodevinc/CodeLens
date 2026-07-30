# CodeLens

A full-stack AI code review platform: paste a code snippet, get back a structured review — issue categories, severity, line numbers, and a 0-100 score — with the results tracked over time on a dashboard.

Built as a portfolio piece to demonstrate end-to-end ownership of a production-shaped system: backend API design, auth, a real database layer, a tested AI integration with a graceful fallback, a typed React frontend, and CI.

## Why it's built this way

The review engine calls the OpenAI API when `OPENAI_API_KEY` is set, but falls back to a deterministic rule-based static analyzer when it isn't. That means:

- Anyone can clone this and run it with zero secrets and zero cost — the demo always works.
- The AI integration is decoupled behind one function (`review_code`) so swapping models or adding a second provider is a one-file change.
- The fallback path is itself real, tested code (bare-except detection, hardcoded-secret detection, line-length checks, etc.) — not a stub.

## Architecture

```mermaid
flowchart LR
    subgraph Frontend [React + TypeScript]
        A[Login / Register] --> B[Submit Code]
        B --> C[Dashboard]
    end

    subgraph Backend [FastAPI]
        D[/auth — JWT/]
        E[/reviews — CRUD/]
        F[AI Review Engine]
    end

    subgraph Data
        G[(SQLite / Postgres)]
    end

    subgraph AI
        H[OpenAI API]
        I[Rule-based fallback]
    end

    B -- POST /reviews --> E
    C -- GET /reviews, /reviews/stats --> E
    A -- POST /auth/login, /auth/register --> D
    E --> F
    F -- if OPENAI_API_KEY set --> H
    F -- otherwise --> I
    D --> G
    E --> G
```

## Tech stack

**Backend:** Python, FastAPI, SQLAlchemy, JWT auth (PyJWT), pytest, Docker
**Frontend:** React, TypeScript, Vite, Tailwind CSS, React Router, Recharts, Axios
**AI:** OpenAI API with a rule-based static-analysis fallback
**CI:** GitHub Actions (backend tests + frontend build on every push)

## Project structure

```
codelens/
├── backend/
│   ├── app/
│   │   ├── main.py          # FastAPI app, CORS, router registration
│   │   ├── models.py        # SQLAlchemy models (User, Review)
│   │   ├── schemas.py       # Pydantic request/response schemas
│   │   ├── auth.py          # Password hashing (PBKDF2) + JWT
│   │   ├── ai_review.py     # Review engine: OpenAI + rule-based fallback
│   │   └── routers/
│   │       ├── auth.py      # /auth/register, /auth/login, /auth/me
│   │       └── reviews.py   # /reviews (CRUD) + /reviews/stats
│   ├── tests/                # pytest suite, 9 tests covering auth + reviews
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── pages/            # Login, Register, Submit, Dashboard
│   │   ├── components/       # Nav, ProtectedRoute
│   │   ├── context/          # AuthContext (JWT session state)
│   │   └── lib/               # api client, types, formatting helpers
│   └── package.json
└── .github/workflows/ci.yml
```

## Running locally

**Backend**

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # optionally add OPENAI_API_KEY
uvicorn app.main:app --reload
```

API docs at `http://localhost:8000/docs` (FastAPI's auto-generated Swagger UI).

**Frontend**

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

App at `http://localhost:5173`.

**Tests**

```bash
cd backend
pytest -q
# 9 passed
```

## API overview

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| POST | `/auth/register` | — | Create an account |
| POST | `/auth/login` | — | Get a JWT access token |
| GET | `/auth/me` | ✓ | Current user |
| POST | `/reviews` | ✓ | Submit code, get an AI/rule-based review |
| GET | `/reviews` | ✓ | List your review history |
| GET | `/reviews/stats` | ✓ | Aggregate stats for the dashboard |

## Deployment notes

- Backend ships with a `Dockerfile`; swap `DATABASE_URL` to a real Postgres instance for production (SQLAlchemy makes this a one-line change).
- Frontend is a static Vite build (`npm run build` → `dist/`) — deployable to Vercel/Netlify/S+CloudFront.
- CI runs the backend test suite and the frontend production build on every push to `main`.

## Roadmap

- [ ] Streaming review results over WebSocket instead of a single blocking POST
- [ ] Support for reviewing full PR diffs, not just snippets
- [ ] Postgres migration via Alembic
