from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.auth import (
    AuthTokenResponse,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    RegisterRequest,
    UserProfileResponse,
)
from app.services.auth_service import create_eval_user_token, login_user, register_user

router = APIRouter(tags=["auth"])


@router.post(
    "/api/auth/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    user, token, expires_at = register_user(db, payload)
    return AuthTokenResponse(
        access_token=token,
        expires_at=expires_at,
        user=UserProfileResponse.model_validate(user),
    )


@router.post(
    "/api/auth/login",
    response_model=AuthTokenResponse,
    summary="Authenticate and receive a Bearer token",
)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    user, token, expires_at = login_user(db, payload)
    return AuthTokenResponse(
        access_token=token,
        expires_at=expires_at,
        user=UserProfileResponse.model_validate(user),
    )


@router.post(
    "/api/eval/token",
    response_model=EvalTokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an isolated evaluation user and return a usable Bearer token",
)
def eval_token(payload: EvalTokenRequest, db: Session = Depends(get_db)) -> EvalTokenResponse:
    token = create_eval_user_token(db, payload)
    return EvalTokenResponse(token=token)
