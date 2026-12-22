# Twiggy Genie — Production Deployment Guide (Docker + Render + Neon)

## Architecture

```text
One Render Web Service (Docker)
  └── One container (python:3.12-slim + uv + non-root appuser)
        └── One Uvicorn process (app.main:app on 0.0.0.0:$PORT, default 10000)
              ├── GET  /health           (Neon connectivity health check)
              ├── GET  /docs             (Swagger UI)
              ├── *    /api/*            (REST Commerce API + /api/eval/token)
              └── *    /mcp              (Remote MCP Server — Streamable HTTP, 8 tools)
                    └── Existing Neon PostgreSQL database
```

No LLM is hosted in this container. External AI assistants (Claude Desktop, Cursor, MCP Inspector, automated graders) connect directly to `/mcp` using a Bearer token.

---

## Prerequisites

1. A **public GitHub repository** (created after the brief unlocks).
2. A [Render](https://render.com/) account (Free tier is acceptable; idle services sleep and wake on request).
3. Your existing **Neon PostgreSQL** project.
4. **Rotate your Neon database password** in the Neon Console before deploying (the earlier development password was shared in chat and must not be reused).

---

## Database Migration Strategy

Migrations are executed **deliberately before deployment**, never automatically on container startup and never destructively:

```powershell
uv run alembic upgrade head
```

Set `DIRECT_DATABASE_URL` to Neon's non-pooler URL when running Alembic locally or in CI. To seed/refresh the official dataset idempotently (safe to re-run):

```powershell
uv run python scripts/import_dataset.py
```

---

## Local Docker Verification

*(Run once Docker Desktop is started.)*

```powershell
docker build -t twiggy-genie:latest .
docker run --rm -p 10000:10000 `
  -e PORT=10000 `
  -e APP_ENV=production `
  -e DEBUG=false `
  -e DATABASE_URL="postgresql://USER:ROTATED_PASSWORD@ep-xxx-pooler.REGION.aws.neon.tech/neondb?sslmode=require" `
  -e DIRECT_DATABASE_URL="postgresql://USER:ROTATED_PASSWORD@ep-xxx.REGION.aws.neon.tech/neondb?sslmode=require" `
  -e CORS_ORIGINS="http://localhost:3000" `
  twiggy-genie:latest
```

---

## Render Deployment Steps

1. Push this repository to your **public GitHub repo**.
2. In Render Dashboard: **New → Web Service** (or **New → Blueprint** using `render.yaml`).
3. Connect the GitHub repository and select:
   - **Runtime:** Docker
   - **Dockerfile Path:** `./Dockerfile`
   - **Plan:** Free (single Web Service only)
   - **Health Check Path:** `/health`
4. In **Environment Variables**, set:

| Variable | Required | Value |
| --- | --- | --- |
| `DATABASE_URL` | **Yes** | Rotated Neon **pooled** URL (`-pooler`, `?sslmode=require`) |
| `DIRECT_DATABASE_URL` | Recommended | Rotated Neon **direct** (non-pooler) URL |
| `CORS_ORIGINS` | **Yes** | Comma-separated allowed frontend origins |
| `APP_ENV` | Yes | `production` |
| `DEBUG` | Yes | `false` |
| `DB_POOL_SIZE` | Optional | `5` |
| `DB_MAX_OVERFLOW` | Optional | `5` |
| `DB_POOL_RECYCLE` | Optional | `300` |
| `ACCESS_TOKEN_EXPIRE_HOURS` | Optional | `168` |
| `EVAL_TOKEN_EXPIRE_HOURS` | Optional | `24` |
| `ORDER_STAGE_SECONDS` | Optional | `60` |
| `CONFIRMATION_EXPIRE_MINUTES` | Optional | `5` |
| `HIGH_VALUE_ORDER_THRESHOLD` | Optional | `2000` |
| `DATASET_DIR` | Optional | `data/dataset` |

   *(Do **not** set `TEST_DATABASE_URL` in production.)*
5. Click **Create Web Service** and wait for the build + `/health` check to turn **Live**.

---

## Post-Deployment Verification (`curl`)

Replace `<BASE_URL>` with your Render URL (e.g. `https://twiggy-genie.onrender.com`).

### 1. Health check
```bash
curl -sS "<BASE_URL>/health"
```

### 2. REST API (restaurants)
```bash
curl -sS "<BASE_URL>/api/restaurants?city=Bengaluru&is_open=true&page_size=3"
```

### 3. Mint an evaluation Bearer token
```bash
TOKEN=$(curl -sS -X POST "<BASE_URL>/api/eval/token" \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}' \
  | python3 -c "import sys, json; print(json.load(sys.stdin)['token'])")
echo "Token minted (length=${#TOKEN})"
```

### 4. MCP authentication failure (must return 401)
```bash
curl -i -sS -X POST "<BASE_URL>/mcp" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

### 5. MCP `initialize`
```bash
curl -sS -X POST "<BASE_URL>/mcp" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"curl-check","version":"1.0"}}}'
```

### 6. MCP `tools/list` (must return exactly 8 tools)
```bash
curl -sS -X POST "<BASE_URL>/mcp" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/list"}'
```

---

## Connecting External MCP Clients

- **Endpoint URL:** `https://<YOUR-RENDER-DOMAIN>/mcp`
- **Transport:** Streamable HTTP
- **Auth Header:** `Authorization: Bearer <token>` (obtained via `POST /api/eval/token` or `POST /api/auth/login`)

Example MCP client JSON config (for clients supporting remote Streamable HTTP with headers):

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://<YOUR-RENDER-DOMAIN>/mcp",
      "headers": {
        "Authorization": "Bearer <YOUR_TOKEN>"
      }
    }
  }
}
```
