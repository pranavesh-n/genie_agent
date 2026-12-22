from sqlalchemy import Boolean, CheckConstraint, Float, Index, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class Restaurant(TimestampMixin, Base):
    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("rating IS NULL OR (rating >= 0 AND rating <= 5)", name="ck_rest_rating"),
        CheckConstraint(
            "price_band IS NULL OR (price_band >= 1 AND price_band <= 4)",
            name="ck_rest_price_band",
        ),
        CheckConstraint("lat IS NULL OR (lat >= -90 AND lat <= 90)", name="ck_rest_lat"),
        CheckConstraint("lng IS NULL OR (lng >= -180 AND lng <= 180)", name="ck_rest_lng"),
        Index("ix_restaurants_city_cuisine", "city", "cuisine"),
        Index("ix_restaurants_open_rating", "is_open", "rating"),
    )

    # Original dataset ID preserved verbatim (e.g., R001..R120)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    city: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    cuisine: Mapped[str] = mapped_column(String(80), nullable=False, index=True)

    rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lng: Mapped[float | None] = mapped_column(Float, nullable=True)

    open_hours: Mapped[str | None] = mapped_column(String(40), nullable=True)
    opens_at: Mapped[str | None] = mapped_column(String(10), nullable=True)
    closes_at: Mapped[str | None] = mapped_column(String(10), nullable=True)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)

    price_band: Mapped[int | None] = mapped_column(SmallInteger, nullable=True, index=True)
    delivery_info: Mapped[str | None] = mapped_column(Text, nullable=True)

    dishes: Mapped[list["Dish"]] = relationship(
        back_populates="restaurant", cascade="all, delete-orphan"
    )
