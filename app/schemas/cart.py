import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class AddCartItemRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=32)
    quantity: int = Field(ge=1, le=50)


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=1, le=50)


class CartItemResponse(BaseModel):
    id: uuid.UUID
    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool | None
    allergens: list[str] | None
    quantity: int
    unit_price: Decimal
    subtotal: Decimal


class CartResponse(BaseModel):
    id: uuid.UUID | None
    restaurant_id: str | None
    restaurant_name: str | None
    status: str
    items: list[CartItemResponse]
    total_items: int
    total_amount: Decimal
    updated_at: datetime | None
