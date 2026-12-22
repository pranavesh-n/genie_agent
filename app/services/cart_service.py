import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import AppError
from app.models.cart import Cart, CartItem, CartStatus
from app.models.dish import Dish
from app.models.restaurant import Restaurant
from app.models.user import User
from app.schemas.cart import CartItemResponse, CartResponse
from app.utils.safety import evaluate_dish_safety


def _get_active_cart(db: Session, user_id: uuid.UUID, *, for_update: bool = False) -> Cart | None:
    stmt = (
        select(Cart)
        .options(selectinload(Cart.items).selectinload(CartItem.dish), selectinload(Cart.restaurant))
        .where(Cart.user_id == user_id, Cart.status == CartStatus.ACTIVE.value)
        .execution_options(populate_existing=True)
    )
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def serialize_cart(cart: Cart | None) -> CartResponse:
    if cart is None or not cart.items:
        return CartResponse(
            id=cart.id if cart else None,
            restaurant_id=None,
            restaurant_name=None,
            status=CartStatus.ACTIVE.value,
            items=[],
            total_items=0,
            total_amount=Decimal("0.00"),
            updated_at=cart.updated_at if cart else None,
        )

    item_responses: list[CartItemResponse] = []
    total_amount = Decimal("0.00")
    total_items = 0

    for item in sorted(cart.items, key=lambda row: row.created_at):
        # Always compute from authoritative current dish price in DB
        unit_price = Decimal(item.dish.price).quantize(Decimal("0.01"))
        subtotal = (unit_price * item.quantity).quantize(Decimal("0.01"))
        total_amount += subtotal
        total_items += item.quantity
        item_responses.append(
            CartItemResponse(
                id=item.id,
                dish_id=item.dish_id,
                dish_name=item.dish.name,
                veg_type=item.dish.veg_type,
                jain_friendly=item.dish.jain_friendly,
                allergens=item.dish.allergens,
                quantity=item.quantity,
                unit_price=unit_price,
                subtotal=subtotal,
            )
        )

    return CartResponse(
        id=cart.id,
        restaurant_id=cart.restaurant_id,
        restaurant_name=cart.restaurant.name if cart.restaurant else None,
        status=cart.status,
        items=item_responses,
        total_items=total_items,
        total_amount=total_amount.quantize(Decimal("0.01")),
        updated_at=cart.updated_at,
    )


def get_cart(db: Session, user: User) -> CartResponse:
    return serialize_cart(_get_active_cart(db, user.id))


def add_cart_item(db: Session, user: User, dish_id: str, quantity: int) -> CartResponse:
    dish = db.get(Dish, dish_id)
    if dish is None:
        raise AppError(
            status_code=404,
            code="DISH_NOT_FOUND",
            message=f"Dish '{dish_id}' was not found.",
        )

    if not dish.is_available:
        raise AppError(
            status_code=409,
            code="DISH_UNAVAILABLE",
            message=f"Dish '{dish.name}' is currently unavailable.",
        )

    restaurant = db.get(Restaurant, dish.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise AppError(
            status_code=409,
            code="RESTAURANT_CLOSED",
            message="This restaurant is currently closed and cannot accept items.",
            details={"restaurant_id": dish.restaurant_id},
        )

    # Server-side dietary & allergen safety enforcement (never delegated to AI agent)
    safety = evaluate_dish_safety(user.diet, user.allergens, dish)
    if not safety.is_allowed:
        raise AppError(
            status_code=422,
            code=f"SAFETY_{safety.status.value.upper()}",
            message=safety.reasons[0] if safety.reasons else "Dish failed safety validation.",
            details={
                "dish_id": dish.id,
                "safety_status": safety.status.value,
                "reasons": safety.reasons,
            },
        )

    cart = _get_active_cart(db, user.id, for_update=True)
    if cart is None:
        cart = Cart(
            user_id=user.id,
            restaurant_id=dish.restaurant_id,
            status=CartStatus.ACTIVE.value,
        )
        db.add(cart)
        db.flush()
    elif cart.items and cart.restaurant_id and cart.restaurant_id != dish.restaurant_id:
        raise AppError(
            status_code=409,
            code="CART_RESTAURANT_CONFLICT",
            message=(
                f"Your cart already contains items from restaurant '{cart.restaurant_id}'. "
                "Clear your cart before adding items from a different restaurant."
            ),
            details={
                "current_restaurant_id": cart.restaurant_id,
                "requested_restaurant_id": dish.restaurant_id,
            },
        )
    elif not cart.items:
        cart.restaurant_id = dish.restaurant_id

    existing = next((item for item in cart.items if item.dish_id == dish.id), None)
    if existing is not None:
        new_qty = existing.quantity + quantity
        if new_qty > 50:
            raise AppError(
                status_code=422,
                code="INVALID_QUANTITY",
                message="Maximum quantity per dish is 50.",
            )
        existing.quantity = new_qty
        existing.price_snapshot = Decimal(dish.price).quantize(Decimal("0.01"))
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=quantity,
                price_snapshot=Decimal(dish.price).quantize(Decimal("0.01")),
            )
        )

    db.commit()
    return serialize_cart(_get_active_cart(db, user.id))


def update_cart_item(
    db: Session, user: User, item_id: uuid.UUID, quantity: int
) -> CartResponse:
    cart = _get_active_cart(db, user.id, for_update=True)
    if cart is None:
        raise AppError(
            status_code=404,
            code="CART_ITEM_NOT_FOUND",
            message="Cart item was not found.",
        )

    item = next((row for row in cart.items if row.id == item_id), None)
    if item is None:
        raise AppError(
            status_code=404,
            code="CART_ITEM_NOT_FOUND",
            message="Cart item was not found.",
        )

    if not item.dish.is_available:
        raise AppError(
            status_code=409,
            code="DISH_UNAVAILABLE",
            message=f"Dish '{item.dish.name}' is currently unavailable.",
        )

    restaurant = db.get(Restaurant, item.dish.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise AppError(
            status_code=409,
            code="RESTAURANT_CLOSED",
            message="This restaurant is currently closed and cannot accept cart updates.",
            details={"restaurant_id": item.dish.restaurant_id},
        )

    safety = evaluate_dish_safety(user.diet, user.allergens, item.dish)
    if not safety.is_allowed:
        raise AppError(
            status_code=422,
            code=f"SAFETY_{safety.status.value.upper()}",
            message=safety.reasons[0] if safety.reasons else "Dish failed safety validation.",
            details={
                "dish_id": item.dish.id,
                "safety_status": safety.status.value,
                "reasons": safety.reasons,
            },
        )

    item.quantity = quantity
    item.price_snapshot = Decimal(item.dish.price).quantize(Decimal("0.01"))
    db.commit()
    return serialize_cart(_get_active_cart(db, user.id))


def delete_cart_item(db: Session, user: User, item_id: uuid.UUID) -> CartResponse:
    cart = _get_active_cart(db, user.id, for_update=True)
    if cart is None:
        raise AppError(
            status_code=404,
            code="CART_ITEM_NOT_FOUND",
            message="Cart item was not found.",
        )

    item = next((row for row in cart.items if row.id == item_id), None)
    if item is None:
        raise AppError(
            status_code=404,
            code="CART_ITEM_NOT_FOUND",
            message="Cart item was not found.",
        )

    db.delete(item)
    db.flush()

    remaining = [row for row in cart.items if row.id != item_id]
    if not remaining:
        cart.restaurant_id = None

    db.commit()
    return serialize_cart(_get_active_cart(db, user.id))


def clear_cart(db: Session, user: User) -> CartResponse:
    cart = _get_active_cart(db, user.id, for_update=True)
    if cart is not None:
        for item in list(cart.items):
            db.delete(item)
        cart.restaurant_id = None
        db.commit()
    return serialize_cart(_get_active_cart(db, user.id))
