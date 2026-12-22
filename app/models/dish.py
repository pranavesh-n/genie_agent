from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class VegType(StrEnum):
    VEG = "veg"
    EGG = "egg"
    NONVEG = "nonveg"
    UNKNOWN = "unknown"


class Dish(TimestampMixin, Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint(
            "veg_type IN ('veg', 'egg', 'nonveg', 'unknown')",
            name="ck_dishes_veg_type_valid",
        ),
        CheckConstraint("price >= 0", name="ck_dishes_price_non_negative"),
        CheckConstraint(
            "spice_level IS NULL OR (spice_level >= 0 AND spice_level <= 5)",
            name="ck_dishes_spice_level",
        ),
        CheckConstraint(
            "prep_minutes IS NULL OR prep_minutes >= 0",
            name="ck_dishes_prep_minutes",
        ),
        CheckConstraint(
            "rating IS NULL OR (rating >= 0 AND rating <= 5)",
            name="ck_dishes_rating",
        ),
        Index("ix_dishes_restaurant_price", "restaurant_id", "price"),
        Index("ix_dishes_diet_filters", "veg_type", "jain_friendly"),
    )

    # Original dataset ID preserved verbatim (e.g., D0001..D3000)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("restaurants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, index=True)
    veg_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    # Nullable so missing Jain classification is represented as UNKNOWN, never assumed safe
    jain_friendly: Mapped[bool | None] = mapped_column(Boolean, nullable=True, index=True)

    # Nullable arrays preserve UNKNOWN vs explicitly empty list []
    ingredients: Mapped[list[str] | None] = mapped_column(ARRAY(String(80)), nullable=True)
    allergens: Mapped[list[str] | None] = mapped_column(ARRAY(String(50)), nullable=True)

    spice_level: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    prep_minutes: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)

    restaurant: Mapped["Restaurant"] = relationship(back_populates="dishes")
