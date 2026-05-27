# Production REST API — FastAPI + JWT + Redis

A production-grade REST API built with FastAPI, demonstrating:
- **JWT Authentication** (access + refresh tokens)
- **Redis Caching** (sliding-window cache with TTL)
- **Rate Limiting** (sliding window algorithm, 60 req/min)
- **Role-Based Access Control** (user vs admin)
- **Pagination** on list endpoints
- **Input validation** via Pydantic v2
- **CI/CD** via GitHub Actions

---

## Architecture

```
┌─────────────┐     ┌──────────────────────────────────────┐     ┌──────────┐
│   Client    │────▶│  Rate Limiter (middleware)            │────▶│  Redis   │
└─────────────┘     │  JWT Auth (dependency injection)      │     │  Cache   │
                    │                                       │     └──────────┘
                    │  Routers                              │
                    │  ├── /auth   (register/login/refresh) │     ┌──────────┐
                    │  ├── /users  (CRUD + cache)           │────▶│ SQLite/  │
                    │  └── /items  (CRUD + cache + search)  │     │ Postgres │
                    └──────────────────────────────────────┘     └──────────┘
```

## Quick Start

```bash
# 1. Clone & install
pip install -r requirements.txt

# 2. Run (Redis optional — caching degrades gracefully)
uvicorn app.main:app --reload

# 3. Or with Docker (includes Redis)
docker-compose up
```

API docs at: http://localhost:8000/docs

## Key Endpoints

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| POST | /api/v1/auth/register | ❌ | Register new user |
| POST | /api/v1/auth/login | ❌ | Get JWT tokens |
| POST | /api/v1/auth/refresh | ❌ | Refresh access token |
| GET | /api/v1/auth/me | ✅ | Current user profile |
| GET | /api/v1/items/ | ✅ | List items (paginated) |
| POST | /api/v1/items/ | ✅ | Create item |
| PATCH | /api/v1/items/{id} | ✅ | Update item |
| DELETE | /api/v1/items/{id} | ✅ | Delete item |
| GET | /api/v1/users/ | 👑 Admin | List all users |

## Rate Limiting

Sliding window algorithm — 60 requests/minute per user (or IP if unauthenticated).

Response headers on every request:
```
X-RateLimit-Limit: 60
X-RateLimit-Remaining: 58
X-RateLimit-Reset: 1748345678
```

429 response when exceeded:
```json
{ "detail": "Rate limit exceeded. Max 60 requests/minute." }
```

## JWT Flow

```
Register → Login → [Access Token (30 min)] → API Calls
                └── [Refresh Token (7 days)] → /auth/refresh → New Access Token
```

## Caching Strategy

| Resource | Cache Key | TTL |
|----------|-----------|-----|
| User by ID | `api:users:{id}` | 120s |
| User list | `api:users:list:{skip}:{limit}` | 60s |
| Item by ID | `api:items:{id}` | 120s |
| Item list | `api:items:list:{user_id}:{page}:{per_page}:` | 60s |

Cache is **invalidated on write** (update/delete). If Redis is down, requests fall through to DB — no outage.

## Running Tests

```bash
pytest tests/ -v
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `SECRET_KEY` | (required) | JWT signing key — use 256-bit random string in prod |
| `DATABASE_URL` | `sqlite:///./app.db` | SQLAlchemy DB URL |
| `REDIS_URL` | `redis://localhost:6379` | Redis connection URL |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | JWT access token lifetime |
| `RATE_LIMIT_PER_MINUTE` | `60` | Max requests per minute |
