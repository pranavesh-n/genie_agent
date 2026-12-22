from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.routes import auth, cart, orders, profile, restaurants
from app.core.config import get_settings
from app.core.database import engine
from app.core.exceptions import AppError
from app.mcp_server import build_mcp_asgi_app

logger = logging.getLogger(__name__)
settings = get_settings()

mcp_server, mcp_asgi_app = build_mcp_asgi_app()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    async with mcp_server.session_manager.run():
        yield


app = FastAPI(
    title=settings.app_name,
    version="2.0.0",
    description=(
        "Twiggy Genie V2 backend: PostgreSQL commerce API, user auth & profiles, "
        "dietary/allergen safety, order confirmation & lifecycle, and remote Streamable HTTP MCP server at /mcp."
    ),
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(AppError)
async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
            }
        },
    )


@app.exception_handler(RequestValidationError)
async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Request validation failed.",
                "details": {"errors": jsonable_encoder(exc.errors())},
            }
        },
    )


@app.exception_handler(Exception)
async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled exception during request processing", exc_info=exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected internal error occurred.",
                "details": {},
            }
        },
    )


@app.get("/", tags=["system"], summary="API root index")
def root() -> dict[str, str]:
    return {
        "name": settings.app_name,
        "version": "1.0.0",
        "docs": "/docs",
        "redoc": "/redoc",
        "health": "/health",
        "restaurants": "/api/restaurants",
    }


@app.get("/ping", tags=["system"], summary="Lightweight keep-alive ping (no database query)")
def ping() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health", tags=["system"], summary="Health check including PostgreSQL connectivity")
def health_check() -> JSONResponse:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"status": "ok", "database": "connected"},
        )
    except SQLAlchemyError:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "degraded", "database": "unavailable"},
        )


app.include_router(auth.router)
app.include_router(profile.router)
app.include_router(restaurants.router)
app.include_router(cart.router)
app.include_router(orders.router)

# Mount remote MCP Streamable HTTP server at /mcp (and handle /mcp without 307 redirect)
app.router.add_route("/mcp", mcp_asgi_app, methods=["GET", "POST", "DELETE", "OPTIONS"])
app.mount("/mcp", mcp_asgi_app)
