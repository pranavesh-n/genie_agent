# Twiggy Genie — Production Dockerfile (Single Uvicorn process: FastAPI REST + /mcp Streamable HTTP)
FROM python:3.12-slim

# Copy uv binary from official astral image
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON=/usr/local/bin/python3.12 \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH" \
    PORT=10000

WORKDIR /app

# Create non-root runtime user
RUN groupadd --system appgroup && useradd --system --gid appgroup --home /app appuser

# Install locked runtime dependencies first (maximizes Docker layer caching)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --python /usr/local/bin/python3.12

# Copy application source, migrations, and dataset ingestion assets
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini
COPY scripts ./scripts
COPY data ./data

RUN chown -R appuser:appgroup /app

USER appuser

EXPOSE 10000

# Bind to 0.0.0.0 and Render's dynamic $PORT (default 10000).
# Single Uvicorn process serves both REST (/api/*, /health, /docs) and remote MCP (/mcp).
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000}"]
