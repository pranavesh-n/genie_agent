import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.security import (
    generate_opaque_token,
    hash_password,
    hash_token,
    token_expiry,
    verify_password,
)
from app.models.user import User, UserToken
from app.schemas.auth import (
    EvalTokenRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
)


def _issue_token(db: Session, user: User, hours: int, label: str) -> tuple[str, datetime]:
    raw_token, token_digest = generate_opaque_token()
    expires_at = token_expiry(hours)
    db.add(
        UserToken(
            user_id=user.id,
            token_hash=token_digest,
            label=label,
            expires_at=expires_at,
        )
    )
    db.flush()
    return raw_token, expires_at


def register_user(db: Session, payload: RegisterRequest) -> tuple[User, str, datetime]:
    settings = get_settings()
    email = payload.email.lower().strip()

    user = User(
        name=payload.name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        city=payload.city.strip() if payload.city else None,
        address=payload.address.strip() if payload.address else None,
        diet=payload.diet.value,
        allergens=payload.allergens,
        default_budget=payload.default_budget,
        is_eval_user=False,
    )
    db.add(user)
    try:
        db.flush()
        raw_token, expires_at = _issue_token(
            db, user, settings.access_token_expire_hours, label="register"
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            status_code=409,
            code="EMAIL_ALREADY_EXISTS",
            message="An account with this email already exists.",
        ) from exc

    db.refresh(user)
    return user, raw_token, expires_at


def login_user(db: Session, payload: LoginRequest) -> tuple[User, str, datetime]:
    settings = get_settings()
    email = payload.email.lower().strip()
    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(payload.password, user.password_hash):
        raise AppError(
            status_code=401,
            code="INVALID_CREDENTIALS",
            message="Invalid email or password.",
        )

    raw_token, expires_at = _issue_token(
        db, user, settings.access_token_expire_hours, label="login"
    )
    db.commit()
    db.refresh(user)
    return user, raw_token, expires_at


def create_eval_user_token(db: Session, payload: EvalTokenRequest) -> str:
    """Create a fresh isolated evaluation user and return a usable Bearer token."""
    settings = get_settings()
    unique_suffix = uuid.uuid4().hex
    random_secret = secrets.token_urlsafe(24)

    user = User(
        name=f"Eval User {unique_suffix[:8]}",
        email=f"eval-{unique_suffix}@eval.twiggy.app",
        password_hash=hash_password(random_secret),
        city=payload.city.strip(),
        address=None,
        diet=payload.diet.value,
        allergens=payload.allergens,
        default_budget=payload.budget,
        is_eval_user=True,
    )
    db.add(user)
    db.flush()
    raw_token, _ = _issue_token(
        db, user, settings.eval_token_expire_hours, label="eval"
    )
    db.commit()
    return raw_token


def resolve_user_by_token(db: Session, raw_token: str) -> User | None:
    if not raw_token:
        return None
    digest = hash_token(raw_token)
    now = datetime.now(UTC)
    stmt = (
        select(User)
        .join(UserToken, UserToken.user_id == User.id)
        .where(
            UserToken.token_hash == digest,
            UserToken.revoked_at.is_(None),
            UserToken.expires_at > now,
        )
    )
    return db.scalar(stmt)


def update_user_profile(
    db: Session, user: User, payload: ProfileUpdateRequest
) -> User:
    if payload.name is not None:
        user.name = payload.name.strip()
    if payload.city is not None:
        user.city = payload.city.strip()
    if payload.address is not None:
        user.address = payload.address.strip()
    if payload.diet is not None:
        user.diet = payload.diet.value
    if payload.allergens is not None:
        user.allergens = payload.allergens
    if payload.default_budget is not None:
        user.default_budget = payload.default_budget

    db.add(user)
    db.commit()
    db.refresh(user)
    return user
