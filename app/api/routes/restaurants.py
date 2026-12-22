from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_optional_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.dish import DishResponse
from app.schemas.restaurant import RestaurantResponse
from app.services.restaurant_service import (
    get_restaurant,
    get_restaurant_menu,
    list_restaurants,
)

router = APIRouter(prefix="/api/restaurants", tags=["restaurants"])


@router.get(
    "",
    response_model=PaginatedResponse[RestaurantResponse],
    summary="List and filter restaurants",
)
def search_restaurants(
    city: str | None = Query(default=None, max_length=80),
    cuisine: str | None = Query(default=None, max_length=80),
    veg_only: bool = Query(default=False, description="Only restaurants with available veg dishes"),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    min_price_band: int | None = Query(default=None, ge=1, le=4),
    max_price_band: int | None = Query(default=None, ge=1, le=4),
    max_dish_price: Decimal | None = Query(default=None, gt=0),
    is_open: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> PaginatedResponse[RestaurantResponse]:
    rows, total, total_pages = list_restaurants(
        db,
        city=city,
        cuisine=cuisine,
        veg_only=veg_only,
        min_rating=min_rating,
        min_price_band=min_price_band,
        max_price_band=max_price_band,
        max_dish_price=max_dish_price,
        is_open=is_open,
        page=page,
        page_size=page_size,
    )
    return PaginatedResponse[RestaurantResponse](
        items=[RestaurantResponse.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get(
    "/{restaurant_id}",
    response_model=RestaurantResponse,
    summary="Get restaurant details by dataset ID",
)
def read_restaurant(restaurant_id: str, db: Session = Depends(get_db)) -> RestaurantResponse:
    return RestaurantResponse.model_validate(get_restaurant(db, restaurant_id))


@router.get(
    "/{restaurant_id}/menu",
    response_model=list[DishResponse],
    summary="Get restaurant menu (includes safety status when authenticated)",
)
def read_restaurant_menu(
    restaurant_id: str,
    veg_type: str | None = Query(default=None, pattern="^(veg|egg|nonveg|unknown)$"),
    jain_only: bool = Query(default=False),
    max_price: Decimal | None = Query(default=None, gt=0),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> list[DishResponse]:
    return get_restaurant_menu(
        db,
        restaurant_id,
        user=current_user,
        veg_type=veg_type,
        jain_only=jain_only,
        max_price=max_price,
        max_spice=max_spice,
    )
