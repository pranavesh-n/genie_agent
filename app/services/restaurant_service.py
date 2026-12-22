import math
from decimal import Decimal

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.dish import Dish, VegType
from app.models.restaurant import Restaurant
from app.models.user import User
from app.schemas.dish import DishResponse, DishSafetySummary
from app.utils.safety import evaluate_dish_safety


def list_restaurants(
    db: Session,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    min_rating: float | None = None,
    min_price_band: int | None = None,
    max_price_band: int | None = None,
    max_dish_price: Decimal | None = None,
    is_open: bool | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Restaurant], int, int]:
    stmt = select(Restaurant)

    if city:
        stmt = stmt.where(func.lower(Restaurant.city) == city.strip().lower())
    if cuisine:
        stmt = stmt.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if min_price_band is not None:
        stmt = stmt.where(Restaurant.price_band >= min_price_band)
    if max_price_band is not None:
        stmt = stmt.where(Restaurant.price_band <= max_price_band)
    if is_open is not None:
        stmt = stmt.where(Restaurant.is_open.is_(is_open))
    if veg_only:
        has_veg = exists(
            select(Dish.id).where(
                Dish.restaurant_id == Restaurant.id,
                Dish.veg_type == VegType.VEG.value,
                Dish.is_available.is_(True),
            )
        )
        stmt = stmt.where(has_veg)
    if max_dish_price is not None:
        has_affordable = exists(
            select(Dish.id).where(
                Dish.restaurant_id == Restaurant.id,
                Dish.price <= max_dish_price,
                Dish.is_available.is_(True),
            )
        )
        stmt = stmt.where(has_affordable)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    total_pages = math.ceil(total / page_size) if total > 0 else 0

    rows = list(
        db.scalars(
            stmt.order_by(Restaurant.rating.desc().nullslast(), Restaurant.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return rows, total, total_pages


def get_restaurant(db: Session, restaurant_id: str) -> Restaurant:
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise AppError(
            status_code=404,
            code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{restaurant_id}' was not found.",
        )
    return restaurant


def get_restaurant_menu(
    db: Session,
    restaurant_id: str,
    *,
    user: User | None = None,
    veg_type: str | None = None,
    jain_only: bool = False,
    max_price: Decimal | None = None,
    max_spice: int | None = None,
) -> list[DishResponse]:
    get_restaurant(db, restaurant_id)

    stmt = select(Dish).where(Dish.restaurant_id == restaurant_id)
    if veg_type:
        stmt = stmt.where(func.lower(Dish.veg_type) == veg_type.strip().lower())
    if jain_only:
        stmt = stmt.where(Dish.jain_friendly.is_(True))
    if max_price is not None:
        stmt = stmt.where(Dish.price <= max_price)
    if max_spice is not None:
        stmt = stmt.where(Dish.spice_level <= max_spice)

    dishes = list(db.scalars(stmt.order_by(Dish.price.asc(), Dish.id.asc())).all())
    results: list[DishResponse] = []
    for dish in dishes:
        safety_summary: DishSafetySummary | None = None
        if user is not None:
            safety = evaluate_dish_safety(user.diet, user.allergens, dish)
            safety_summary = DishSafetySummary(
                status=safety.status.value,
                reasons=safety.reasons,
            )
        results.append(
            DishResponse(
                id=dish.id,
                restaurant_id=dish.restaurant_id,
                name=dish.name,
                description=dish.description,
                price=dish.price,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                ingredients=dish.ingredients,
                allergens=dish.allergens,
                spice_level=dish.spice_level,
                prep_minutes=dish.prep_minutes,
                rating=dish.rating,
                is_available=dish.is_available,
                safety=safety_summary,
            )
        )
    return results
