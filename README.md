# NextWork Learning Platform API

A production-grade backend API for a platform serving 190K+ learners — built to handle 15% week-over-week user growth without flinching.

**Stack:** FastAPI · PostgreSQL · Redis · Docker · SQLAlchemy (async) · Pydantic v2

---

## Why this stack

| Decision | Reasoning |
|---|---|
| **FastAPI + async SQLAlchemy** | Non-blocking I/O end-to-end. At scale, the difference between sync and async is the difference between 500 req/s and 5,000 req/s on the same hardware. |
| **Redis caching with graceful degradation** | Cache misses never crash the app. Every Redis call has a try/except — the DB takes over silently. |
| **Connection pooling (pool_size=10, max_overflow=20)** | Prevents connection exhaustion under burst traffic. `pool_pre_ping=True` validates connections before use — no silent failures. |
| **Async session per request** | Each request gets its own session, committed on success, rolled back on error. No shared state between requests. |
| **PostgreSQL (not SQLite)** | Designed for real workloads. JSONB, partitioning, and full-text search all available when needed. |

---

## Architecture

```
Client Request
      │
      ▼
 FastAPI Router
      │
      ├──► Redis Cache ──► HIT: return immediately
      │
      └──► PostgreSQL (async) ──► Miss: query + cache result
```

### Endpoints

| Method | Path | Description | Cached |
|---|---|---|---|
| `GET` | `/api/v1/projects/` | List projects with pagination + filtering | ✅ 5 min TTL |
| `GET` | `/api/v1/projects/{slug}` | Fetch single project | ✅ 10 min TTL |
| `POST` | `/api/v1/projects/` | Create project (invalidates list cache) | — |
| `POST` | `/api/v1/users/` | Register learner | — |
| `GET` | `/api/v1/users/{id}` | Get user profile | — |
| `POST` | `/api/v1/progress/{user_id}/{project_id}` | Start a project (idempotent) | — |
| `PATCH` | `/api/v1/progress/{user_id}/{project_id}` | Update progress status | — |
| `GET` | `/api/v1/progress/{user_id}/stats` | Aggregated learner stats | ✅ 2 min TTL |
| `GET` | `/health` | Health check | — |

---

## Running locally

### With Docker (recommended)

```bash
git clone https://github.com/aparnakalla/nextwork-learning-api
cd nextwork-learning-api
docker-compose up --build
```

API live at `http://localhost:8000`  
Interactive docs at `http://localhost:8000/docs`

### Without Docker

```bash
# Requires: Python 3.12+, PostgreSQL, Redis running locally
pip install -r requirements.txt
cp .env.example .env   # edit DATABASE_URL and REDIS_URL
uvicorn app.main:app --reload
```

---

## Running tests

```bash
pip install -r requirements.txt
pytest tests/ -v
```

Tests use SQLite in-memory — no external services needed.

---

## Project structure

```
nextwork-learning-api/
├── app/
│   ├── main.py              # App entrypoint, lifespan, middleware
│   ├── core/
│   │   └── config.py        # Settings via pydantic-settings + .env
│   ├── db/
│   │   └── session.py       # Async engine, session factory, init_db
│   ├── models/
│   │   └── models.py        # SQLAlchemy ORM models
│   ├── routers/
│   │   ├── projects.py      # Project CRUD + caching
│   │   ├── users.py         # User registration
│   │   └── progress.py      # Progress tracking + stats
│   └── services/
│       └── cache.py         # Redis get/set/delete with graceful degradation
├── tests/
│   └── test_api.py
├── docker-compose.yml
├── Dockerfile
└── requirements.txt
```

---

## Key design decisions

**Cache invalidation strategy:** Write operations delete cache keys by pattern (`projects:list:*`). This is safe for the current scale. At higher scale, consider event-driven invalidation via Pub/Sub.

**Idempotent progress tracking:** Calling `POST /progress/{user_id}/{project_id}` twice returns the existing record rather than erroring. Learners resuming a project don't create duplicate state.

**View count increment:** Incremented asynchronously on fetch without blocking the response. Eventual consistency is fine for analytics data.

**No auth middleware (yet):** JWT auth is the natural next layer — the user model has `hashed_password` ready. Kept out of scope to keep this focused on the infrastructure layer.

---

## What's next at NextWork scale

- **JWT auth** on all write endpoints
- **Rate limiting** per user (Redis-backed token bucket)
- **Database read replicas** for `GET` endpoints as read traffic grows
- **Alembic migrations** for schema versioning
- **Structured logging + tracing** (OpenTelemetry → Grafana)

---

Built by [Aparna Kalla](https://linkedin.com/in/aparna-kalla) · [GitHub](https://github.com/aparnakalla)
