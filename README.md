# Twiggy Genie — V1 Commerce Backend

Twiggy Genie is an AI-powered food-ordering backend designed so users can order food through any AI assistant over MCP. **V1 (Milestone 1)** delivers the **Neon (cloud PostgreSQL)** database foundation, authentication/profile APIs, restaurant/menu discovery, cart & order management, and server-side dietary/allergen safety enforcement.

> MCP server (`/mcp`), confirmation-ID workflow, AI agent, and frontend UI are intentionally scoped to later milestones.

## Architecture (V1)

```
app/
├── main.py              # FastAPI entrypoint, CORS, centralized error handling, /health
├── core/                # Pydantic Settings (Neon URL normalization), SQLAlchemy pool, Argon2id + token hashing
├── models/              # Normalized SQLAlchemy 2.x models (users, user_tokens, restaurants, dishes, carts, orders)
├── schemas/             # Pydantic v2 request/response contracts
├── api/                 # Bearer auth dependencies + REST route handlers
├── services/            # Auth, restaurant, cart, and transactional order business logic
└── utils/safety.py      # Reusable server-side dietary & allergen safety checks (safe / unsafe / unknown)
scripts/import_dataset.py # Idempotent PostgreSQL UPSERT importer for twiggy_genie_v1
alembic/                 # Database migrations (uses DIRECT_DATABASE_URL when set)
tests/                   # Isolated Neon test-branch pytest suite
```

## Tech Stack

- Python 3.12+ (managed via `uv`)
- FastAPI + Uvicorn
- **Neon** (serverless cloud PostgreSQL) + SQLAlchemy 2.x + Alembic + `psycopg` v3
- Pydantic v2 + `pydantic-settings`
- Argon2id (`pwdlib[argon2]`) + opaque SHA-256-hashed Bearer tokens
- pytest + httpx

## Prerequisites

- Python 3.12+
- [`uv`](https://docs.astral.sh/uv/)
- A free [Neon](https://neon.tech/) account (no local PostgreSQL required)

## Setup

### 1. Install dependencies in `.venv`

```powershell
uv sync
```

### 2. Create Neon Databases / Branches

1. Create a Neon project (e.g. `twiggy-genie`).
2. Copy the **Pooled** connection string (`-pooler` hostname, `?sslmode=require`).
3. Copy the **Direct** (non-pooler) connection string for Alembic migrations.
4. Create a separate **database or branch** (e.g. `twiggy_genie_test`) for `TEST_DATABASE_URL` so tests never touch your primary data.

### 3. Configure `.env`

Copy `.env.example` to `.env` and paste your Neon URLs (you can paste `postgresql://...` directly — the app normalizes it to `postgresql+psycopg://`):

```powershell
Copy-Item .env.example .env
```

Never commit `.env` or put database URLs / API keys in any frontend code.

### 4. Run database migrations

```powershell
uv run alembic upgrade head
```

### 5. Import the official dataset into Neon

The official dataset lives in `data/dataset/`. Run the idempotent importer:

```powershell
uv run python scripts/import_dataset.py
```

Expected counts for `twiggy_genie_v1`:
- **120** restaurants (111 open, 9 closed)
- **3,000** dishes (25 per restaurant)

### 6. Run automated tests

Tests run exclusively against `TEST_DATABASE_URL`:

```powershell
uv run pytest -v
```

### 7. Start the FastAPI server

```powershell
uv run uvicorn app.main:app --reload
```

- Health check: `http://127.0.0.1:8000/health`
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

## API Endpoints Overview

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | No | Service & Neon PostgreSQL connectivity check |
| `POST` | `/api/auth/register` | No | Register user & return Bearer token |
| `POST` | `/api/auth/login` | No | Authenticate user & return Bearer token |
| `POST` | `/api/eval/token` | No | Create isolated evaluation user & return `{"token": "..."}` |
| `GET` | `/api/profile` | Bearer | Get authenticated user profile |
| `PATCH` | `/api/profile` | Bearer | Update authenticated user profile |
| `GET` | `/api/restaurants` | No | Search/filter restaurants (city, cuisine, veg_only, min_rating, price_band, max_dish_price, is_open, paginated) |
| `GET` | `/api/restaurants/{restaurant_id}` | No | Get restaurant details by dataset ID |
| `GET` | `/api/restaurants/{restaurant_id}/menu` | Optional Bearer | Get restaurant menu (includes `safety` evaluation when authenticated) |
| `GET` | `/api/cart` | Bearer | View authenticated user's active cart |
| `POST` | `/api/cart/items` | Bearer | Add dish (validates open status, availability, diet/allergen safety, single-restaurant rule) |
| `PATCH` | `/api/cart/items/{item_id}` | Bearer | Update item quantity |
| `DELETE` | `/api/cart/items/{item_id}` | Bearer | Remove item from cart |
| `DELETE` | `/api/cart` | Bearer | Clear active cart |
| `POST` | `/api/orders` | Bearer | Create order from cart (row-locked, server-calculated prices, snapshots, idempotency key) |
| `GET` | `/api/orders` | Bearer | List authenticated user's orders (paginated) |
| `GET` | `/api/orders/{order_id}` | Bearer | Get single order owned by authenticated user |

## Safety & Security Notes

- Passwords are hashed with **Argon2id** and never returned by APIs.
- Authentication uses **opaque cryptographically random Bearer tokens** stored as SHA-256 hashes in `user_tokens`.
- Dietary and allergen checks distinguish **`safe`**, **`unsafe`**, and **`unknown`**. Missing allergen or Jain flags are never assumed safe.
- Restaurant and dish descriptions are stored and returned purely as untrusted data.
- V1 does **not** yet implement the MCP server, confirmation-ID preview/place flow, or AI agent.
