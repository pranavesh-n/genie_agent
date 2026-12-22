import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.cart import AddCartItemRequest, CartResponse, UpdateCartItemRequest
from app.services.cart_service import (
    add_cart_item,
    clear_cart,
    delete_cart_item,
    get_cart,
    update_cart_item,
)

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("", response_model=CartResponse, summary="View the authenticated user's active cart")
def read_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return get_cart(db, current_user)


@router.post(
    "/items",
    response_model=CartResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a dish to the active cart (enforces diet, allergen, open, and single-restaurant rules)",
)
def add_item(
    payload: AddCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return add_cart_item(db, current_user, payload.dish_id, payload.quantity)


@router.patch(
    "/items/{item_id}",
    response_model=CartResponse,
    summary="Update quantity of a cart item",
)
def patch_item(
    item_id: uuid.UUID,
    payload: UpdateCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return update_cart_item(db, current_user, item_id, payload.quantity)


@router.delete(
    "/items/{item_id}",
    response_model=CartResponse,
    summary="Remove a single item from the cart",
)
def remove_item(
    item_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return delete_cart_item(db, current_user, item_id)


@router.delete("", response_model=CartResponse, summary="Clear the active cart")
def empty_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return clear_cart(db, current_user)
