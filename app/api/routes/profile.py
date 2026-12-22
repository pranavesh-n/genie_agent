from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.auth import ProfileUpdateRequest, UserProfileResponse
from app.services.auth_service import update_user_profile

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", response_model=UserProfileResponse, summary="Get authenticated user profile")
def read_profile(current_user: User = Depends(get_current_user)) -> UserProfileResponse:
    return UserProfileResponse.model_validate(current_user)


@router.patch("", response_model=UserProfileResponse, summary="Update authenticated user profile")
def patch_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    updated = update_user_profile(db, current_user, payload)
    return UserProfileResponse.model_validate(updated)
