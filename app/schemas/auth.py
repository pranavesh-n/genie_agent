import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.user import DietPreference
from app.utils.safety import normalize_allergen_list


class RegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    city: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=500)
    diet: DietPreference = DietPreference.VEG
    allergens: list[str] = Field(default_factory=list, max_length=30)
    default_budget: Decimal | None = Field(default=None, gt=0, le=100000)

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, value: list[str]) -> list[str]:
        return normalize_allergen_list(value)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class EvalTokenRequest(BaseModel):
    diet: DietPreference
    allergens: list[str] = Field(default_factory=list, max_length=30)
    city: str = Field(min_length=1, max_length=80)
    budget: Decimal | None = Field(default=None, gt=0, le=100000)

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, value: list[str]) -> list[str]:
        return normalize_allergen_list(value)


class EvalTokenResponse(BaseModel):
    token: str


class UserProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    email: str
    city: str | None
    address: str | None
    diet: str
    allergens: list[str]
    default_budget: Decimal | None
    created_at: datetime
    updated_at: datetime


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserProfileResponse


class ProfileUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    city: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=500)
    diet: DietPreference | None = None
    allergens: list[str] | None = Field(default=None, max_length=30)
    default_budget: Decimal | None = Field(default=None, gt=0, le=100000)

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return normalize_allergen_list(value)
