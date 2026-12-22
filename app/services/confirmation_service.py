"""Confirmation-token workflow for MCP preview_order -> place_order.

Guarantees:
- High-entropy opaque confirmation token (`conf_<secrets.token_urlsafe(32)>`),
  stored SHA-256 hashed in PostgreSQL (never plaintext).
- Bound to authenticated user_id, restaurant_id, exact sorted cart snapshot, and total.
- 5-minute TTL (configurable via CONFIRMATION_EXPIRE_MINUTES).
- Single-use atomic consumption inside a DB transaction (two concurrent place_order
  calls with the same confirmation token can NEVER create duplicate orders).
- Separate explicit approval for orders above ₹2,000 (`requires_high_value_ack`).
"""

import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.security import hash_token
from app.models.cart import Cart, CartItem, CartStatus
from app.models.order import Order, OrderItem, OrderStatus
from app.models.order_confirmation import OrderConfirmation
from app.models.restaurant import Restaurant
from app.models.user import User
from app.services.eta_service import estimate_eta
from app.utils.safety import evaluate_dish_safety


def _build_cart_snapshot(cart: Cart) -> tuple[list[dict[str, Any]], Decimal]:
    """Build deterministic sorted snapshot from authoritative DB dish prices."""
    snapshot: list[dict[str, Any]] = []
    total = Decimal("0.00")
    for item in sorted(cart.items, key=lambda row: row.dish_id):
        unit_price = Decimal(item.dish.price).quantize(Decimal("0.01"))
        subtotal = (unit_price * item.quantity).quantize(Decimal("0.01"))
        total += subtotal
        snapshot.append(
            {
                "dish_id": item.dish_id,
                "dish_name": item.dish.name,
                "quantity": item.quantity,
                "unit_price": str(unit_price),
                "subtotal": str(subtotal),
            }
        )
    return snapshot, total.quantize(Decimal("0.01"))


def _validate_cart_for_checkout(
    db: Session, user: User, *, for_update: bool = False
) -> tuple[Cart, Restaurant, list[dict[str, Any]], Decimal]:
    stmt = (
        select(Cart)
        .options(selectinload(Cart.items).selectinload(CartItem.dish))
        .where(Cart.user_id == user.id, Cart.status == CartStatus.ACTIVE.value)
        .execution_options(populate_existing=True)
    )
    if for_update:
        stmt = stmt.with_for_update()

    cart = db.scalar(stmt)
    if cart is None or not cart.items or cart.restaurant_id is None:
        raise AppError(
            status_code=400,
            code="CART_EMPTY",
            message="Your cart is empty. Add items before previewing or placing an order.",
        )

    restaurant = db.get(Restaurant, cart.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise AppError(
            status_code=409,
            code="RESTAURANT_CLOSED",
            message="This restaurant is currently closed and cannot accept orders.",
            details={"restaurant_id": cart.restaurant_id},
        )

    for cart_item in cart.items:
        dish = cart_item.dish
        if not dish.is_available:
            raise AppError(
                status_code=409,
                code="DISH_UNAVAILABLE",
                message=f"Dish '{dish.name}' is currently unavailable.",
            )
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

    snapshot, total_amount = _build_cart_snapshot(cart)
    return cart, restaurant, snapshot, total_amount


def create_order_preview(
    db: Session,
    user: User,
    *,
    delivery_address: str | None = None,
) -> dict[str, Any]:
    """Validate active cart, compute authoritative total & ETA, mint expiring confirmation token."""
    settings = get_settings()
    cart, restaurant, snapshot, total_amount = _validate_cart_for_checkout(db, user)

    eta = estimate_eta(
        restaurant,
        [item.dish for item in cart.items],
        user_city=user.city,
    )
    high_value_threshold = Decimal(str(settings.high_value_order_threshold)).quantize(
        Decimal("0.01")
    )
    requires_high_value_ack = total_amount > high_value_threshold

    address_snapshot = (
        delivery_address.strip()
        if isinstance(delivery_address, str) and delivery_address.strip()
        else user.address
    )

    raw_confirmation_id = f"conf_{secrets.token_urlsafe(32)}"
    digest = hash_token(raw_confirmation_id)
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.confirmation_expire_minutes)

    confirmation = OrderConfirmation(
        token_hash=digest,
        user_id=user.id,
        restaurant_id=restaurant.id,
        cart_snapshot=snapshot,
        total_amount=total_amount,
        delivery_address_snapshot=address_snapshot,
        eta_minutes=eta.total_eta_minutes,
        requires_high_value_ack=requires_high_value_ack,
        expires_at=expires_at,
    )
    db.add(confirmation)
    db.commit()

    return {
        "confirmation_id": raw_confirmation_id,
        "restaurant_id": restaurant.id,
        "restaurant_name": restaurant.name,
        "items": snapshot,
        "total_amount": str(total_amount),
        "delivery_address": address_snapshot,
        "eta": eta.to_dict(),
        "requires_high_value_ack": requires_high_value_ack,
        "high_value_threshold": str(high_value_threshold),
        "expires_at": expires_at.isoformat(),
        "next_step": (
            "Order exceeds ₹2,000. Present this preview and obtain explicit user approval "
            "for the high-value total before calling place_order with confirm_high_value=true."
            if requires_high_value_ack
            else "Present this preview to the user and obtain explicit confirmation before calling place_order."
        ),
    }


def place_order_with_confirmation(
    db: Session,
    user: User,
    *,
    confirmation_id: str,
    confirm_high_value: bool = False,
) -> dict[str, Any]:
    """Atomically consume confirmation token and create order inside one DB transaction."""
    if not confirmation_id or not confirmation_id.strip():
        raise AppError(
            status_code=400,
            code="CONFIRMATION_REQUIRED",
            message="A valid confirmation_id from preview_order is required to place an order.",
        )

    digest = hash_token(confirmation_id.strip())
    now = datetime.now(UTC)

    # Atomic conditional update prevents concurrent double-consumption / replay attacks.
    consumed_row = db.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.token_hash == digest,
            OrderConfirmation.user_id == user.id,
            OrderConfirmation.used_at.is_(None),
            OrderConfirmation.expires_at > now,
        )
        .values(used_at=now)
        .returning(OrderConfirmation)
    ).scalar_one_or_none()

    if consumed_row is None:
        # Provide an accurate error reason without leaking another user's confirmation data.
        existing = db.scalar(
            select(OrderConfirmation).where(
                OrderConfirmation.token_hash == digest,
                OrderConfirmation.user_id == user.id,
            )
        )
        db.rollback()
        if existing is None:
            raise AppError(
                status_code=403,
                code="INVALID_CONFIRMATION",
                message="Invalid confirmation_id or it does not belong to this user.",
            )
        if existing.used_at is not None:
            raise AppError(
                status_code=409,
                code="CONFIRMATION_ALREADY_USED",
                message="This confirmation_id has already been used. Call preview_order again.",
            )
        raise AppError(
            status_code=409,
            code="CONFIRMATION_EXPIRED",
            message="This confirmation_id has expired. Call preview_order again.",
        )

    try:
        # High-value orders (> ₹2,000) require separate explicit approval.
        if consumed_row.requires_high_value_ack and not confirm_high_value:
            raise AppError(
                status_code=422,
                code="HIGH_VALUE_APPROVAL_REQUIRED",
                message=(
                    f"Order total ₹{consumed_row.total_amount} exceeds the ₹2,000 high-value "
                    "threshold. Explicit user approval is required (confirm_high_value=true)."
                ),
            )

        cart, restaurant, current_snapshot, current_total = _validate_cart_for_checkout(
            db, user, for_update=True
        )

        # Ensure cart contents, restaurant, and prices did not change after preview_order.
        if (
            restaurant.id != consumed_row.restaurant_id
            or current_snapshot != consumed_row.cart_snapshot
            or current_total != Decimal(consumed_row.total_amount).quantize(Decimal("0.01"))
        ):
            raise AppError(
                status_code=409,
                code="CART_CHANGED_AFTER_PREVIEW",
                message=(
                    "Your cart or dish prices changed after preview_order. "
                    "Call preview_order again to generate a fresh confirmation_id."
                ),
            )

        order_items = [
            OrderItem(
                dish_id=entry["dish_id"],
                dish_name_snapshot=entry["dish_name"],
                unit_price_snapshot=Decimal(entry["unit_price"]),
                quantity=entry["quantity"],
                subtotal=Decimal(entry["subtotal"]),
            )
            for entry in current_snapshot
        ]

        order = Order(
            user_id=user.id,
            restaurant_id=restaurant.id,
            status=OrderStatus.PLACED.value,
            total_amount=current_total,
            delivery_address_snapshot=consumed_row.delivery_address_snapshot,
            confirmation_token_hash=consumed_row.token_hash,
            eta_minutes=consumed_row.eta_minutes,
            status_updated_at=now,
            items=order_items,
        )
        db.add(order)
        cart.status = CartStatus.CONVERTED.value
        db.commit()
    except AppError:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            status_code=409,
            code="ORDER_CONFLICT",
            message="Order could not be placed due to a concurrent or conflicting request.",
        ) from exc

    return {
        "order_id": str(order.id),
        "restaurant_id": restaurant.id,
        "restaurant_name": restaurant.name,
        "status": order.status,
        "total_amount": str(current_total),
        "delivery_address": order.delivery_address_snapshot,
        "eta_minutes_estimate": order.eta_minutes,
        "items": current_snapshot,
        "created_at": order.created_at.isoformat(),
    }
