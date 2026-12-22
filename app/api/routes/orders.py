import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.order import CreateOrderRequest, OrderResponse
from app.services.order_service import (
    create_order_from_cart,
    get_user_order,
    list_user_orders,
)

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post(
    "",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an order from the active cart with server-calculated totals and safety checks",
)
def create_order(
    payload: CreateOrderRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    return create_order_from_cart(db, current_user, payload or CreateOrderRequest())


@router.get(
    "",
    response_model=PaginatedResponse[OrderResponse],
    summary="List orders belonging to the authenticated user",
)
def list_orders(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[OrderResponse]:
    items, total, total_pages = list_user_orders(db, current_user, page=page, page_size=page_size)
    return PaginatedResponse[OrderResponse](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get(
    "/{order_id}",
    response_model=OrderResponse,
    summary="Get a single order belonging to the authenticated user",
)
def read_order(
    order_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    return get_user_order(db, current_user, order_id)
