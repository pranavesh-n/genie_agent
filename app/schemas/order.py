import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class CreateOrderRequest(BaseModel):
    delivery_address: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=120)


class OrderItemResponse(BaseModel):
    id: uuid.UUID
    dish_id: str
    dish_name_snapshot: str
    unit_price_snapshot: Decimal
    quantity: int
    subtotal: Decimal


class OrderResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    restaurant_id: str
    restaurant_name: str | None
    status: str
    total_amount: Decimal
    delivery_address_snapshot: str | None
    items: list[OrderItemResponse]
    created_at: datetime
    updated_at: datetime
