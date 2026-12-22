from datetime import datetime

from pydantic import BaseModel, ConfigDict


class RestaurantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str | None
    city: str
    cuisine: str
    rating: float | None
    address: str | None
    lat: float | None
    lng: float | None
    open_hours: str | None
    opens_at: str | None
    closes_at: str | None
    is_open: bool
    price_band: int | None
    delivery_info: str | None
    created_at: datetime
    updated_at: datetime
