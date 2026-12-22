import math
import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import AppError
from app.models.cart import Cart, CartItem, CartStatus
from app.models.order import Order, OrderItem, OrderStatus
from app.models.restaurant import Restaurant
from app.models.user import User
from app.schemas.order import CreateOrderRequest, OrderItemResponse, OrderResponse
from app.utils.safety import evaluate_dish_safety


def serialize_order(order: Order) -> OrderResponse:
    return OrderResponse(
        id=order.id,
        user_id=order.user_id,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant.name if order.restaurant else None,
        status=order.status,
        total_amount=Decimal(order.total_amount).quantize(Decimal("0.01")),
        delivery_address_snapshot=order.delivery_address_snapshot,
        items=[
            OrderItemResponse(
                id=item.id,
                dish_id=item.dish_id,
                dish_name_snapshot=item.dish_name_snapshot,
                unit_price_snapshot=Decimal(item.unit_price_snapshot).quantize(Decimal("0.01")),
                quantity=item.quantity,
                subtotal=Decimal(item.subtotal).quantize(Decimal("0.01")),
            )
            for item in order.items
        ],
        created_at=order.created_at,
        updated_at=order.updated_at,
    )


def _load_order(db: Session, order_id: uuid.UUID, user_id: uuid.UUID) -> Order | None:
    stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.restaurant))
        .where(Order.id == order_id, Order.user_id == user_id)
    )
    return db.scalar(stmt)


def create_order_from_cart(
    db: Session, user: User, payload: CreateOrderRequest
) -> OrderResponse:
    # Idempotent replay guard when caller passes an idempotency_key
    if payload.idempotency_key:
        existing = db.scalar(
            select(Order)
            .options(selectinload(Order.items), selectinload(Order.restaurant))
            .where(
                Order.user_id == user.id,
                Order.idempotency_key == payload.idempotency_key,
            )
        )
        if existing is not None:
            return serialize_order(existing)

    # Row-lock active cart inside transaction to avoid concurrent duplicate orders
    cart = db.scalar(
        select(Cart)
        .options(selectinload(Cart.items).selectinload(CartItem.dish))
        .where(Cart.user_id == user.id, Cart.status == CartStatus.ACTIVE.value)
        .with_for_update()
    )
    if cart is None or not cart.items or cart.restaurant_id is None:
        raise AppError(
            status_code=400,
            code="CART_EMPTY",
            message="Your cart is empty. Add items before placing an order.",
        )

    restaurant = db.get(Restaurant, cart.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise AppError(
            status_code=409,
            code="RESTAURANT_CLOSED",
            message="This restaurant is currently closed and cannot accept new orders.",
            details={"restaurant_id": cart.restaurant_id},
        )

    total_amount = Decimal("0.00")
    order_items: list[OrderItem] = []

    for cart_item in cart.items:
        dish = cart_item.dish
        if not dish.is_available:
            raise AppError(
                status_code=409,
                code="DISH_UNAVAILABLE",
                message=f"Dish '{dish.name}' is no longer available.",
            )

        # Re-run safety checks at order time (user profile may have changed after adding to cart)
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

        unit_price = Decimal(dish.price).quantize(Decimal("0.01"))
        subtotal = (unit_price * cart_item.quantity).quantize(Decimal("0.01"))
        total_amount += subtotal
        order_items.append(
            OrderItem(
                dish_id=dish.id,
                dish_name_snapshot=dish.name,
                unit_price_snapshot=unit_price,
                quantity=cart_item.quantity,
                subtotal=subtotal,
            )
        )

    address_snapshot = (
        payload.delivery_address.strip() if payload.delivery_address else user.address
    )
    order = Order(
        user_id=user.id,
        restaurant_id=restaurant.id,
        status=OrderStatus.PLACED.value,
        total_amount=total_amount.quantize(Decimal("0.01")),
        delivery_address_snapshot=address_snapshot,
        idempotency_key=payload.idempotency_key,
        items=order_items,
    )
    db.add(order)
    cart.status = CartStatus.CONVERTED.value

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if payload.idempotency_key:
            existing = db.scalar(
                select(Order)
                .options(selectinload(Order.items), selectinload(Order.restaurant))
                .where(
                    Order.user_id == user.id,
                    Order.idempotency_key == payload.idempotency_key,
                )
            )
            if existing is not None:
                return serialize_order(existing)
        raise AppError(
            status_code=409,
            code="ORDER_CONFLICT",
            message="Order could not be created due to a conflicting state. Please retry.",
        ) from exc

    loaded = _load_order(db, order.id, user.id)
    assert loaded is not None
    return serialize_order(loaded)


def list_user_orders(
    db: Session, user: User, *, page: int = 1, page_size: int = 20
) -> tuple[list[OrderResponse], int, int]:
    base_stmt = select(Order).where(Order.user_id == user.id)
    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    total_pages = math.ceil(total / page_size) if total > 0 else 0

    orders = list(
        db.scalars(
            base_stmt.options(selectinload(Order.items), selectinload(Order.restaurant))
            .order_by(Order.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return [serialize_order(order) for order in orders], total, total_pages


def get_user_order(db: Session, user: User, order_id: uuid.UUID) -> OrderResponse:
    order = _load_order(db, order_id, user.id)
    if order is None:
        raise AppError(
            status_code=404,
            code="ORDER_NOT_FOUND",
            message=f"Order '{order_id}' was not found.",
        )
    return serialize_order(order)
