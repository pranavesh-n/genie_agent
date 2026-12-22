from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class DishSafetySummary(BaseModel):
    status: str  # "safe" | "unsafe" | "unknown"
    reasons: list[str]


class DishResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    restaurant_id: str
    name: str
    description: str | None
    price: Decimal
    veg_type: str
    jain_friendly: bool | None
    ingredients: list[str] | None
    allergens: list[str] | None
    spice_level: int | None
    prep_minutes: int | None
    rating: float | None
    is_available: bool
    safety: DishSafetySummary | None = None
