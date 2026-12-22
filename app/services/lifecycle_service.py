"""Deterministic lazy order lifecycle progression & cancellation rules.

Works identically across process restarts and multiple workers because effective
status is derived strictly from (now - order.created_at) and ORDER_STAGE_SECONDS.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.models.order import Order, OrderStatus
from app.models.user import User

PROGRESSION_STAGES: tuple[OrderStatus, ...] = (
    OrderStatus.PLACED,
    OrderStatus.ACCEPTED,
    OrderStatus.PREPARING,
    OrderStatus.OUT_FOR_DELIVERY,
    OrderStatus.DELIVERED,
)

CANCELLABLE_STATUSES: frozenset[str] = frozenset(
    {OrderStatus.PLACED.value, OrderStatus.ACCEPTED.value}
)


def compute_effective_status(
    order: Order,
    *,
    now: datetime | None = None,
    stage_seconds: int | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Calculate the order's effective lifecycle status and timeline deterministically."""
    settings = get_settings()
    step_s = stage_seconds if stage_seconds is not None else settings.order_stage_seconds
    current_time = now or datetime.now(UTC)

    created_at = order.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)

    if order.status == OrderStatus.CANCELLED.value:
        timeline = [
            {
                "status": OrderStatus.PLACED.value,
                "timestamp": created_at.isoformat(),
                "completed": True,
            },
            {
                "status": OrderStatus.CANCELLED.value,
                "timestamp": (
                    order.status_updated_at.isoformat()
                    if order.status_updated_at
                    else current_time.isoformat()
                ),
                "completed": True,
            },
        ]
        return OrderStatus.CANCELLED.value, timeline

    elapsed_seconds = max(0.0, (current_time - created_at).total_seconds())
    stage_index = (
        len(PROGRESSION_STAGES) - 1
        if step_s <= 0
        else min(int(elapsed_seconds // step_s), len(PROGRESSION_STAGES) - 1)
    )
    effective_status = PROGRESSION_STAGES[stage_index].value

    timeline = []
    for idx, stage in enumerate(PROGRESSION_STAGES):
        stage_ts = created_at + timedelta(seconds=idx * max(step_s, 0))
        timeline.append(
            {
                "status": stage.value,
                "timestamp": stage_ts.isoformat(),
                "completed": idx <= stage_index,
            }
        )
    return effective_status, timeline


def _load_user_order(db: Session, user: User, order_id: str | None) -> Order:
    base = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.restaurant))
        .where(Order.user_id == user.id)
    )
    if order_id:
        import uuid

        try:
            parsed_id = uuid.UUID(order_id)
        except ValueError as exc:
            raise AppError(
                status_code=400,
                code="INVALID_ORDER_ID",
                message=f"'{order_id}' is not a valid order ID.",
            ) from exc
        order = db.scalar(base.where(Order.id == parsed_id))
    else:
        order = db.scalar(base.order_by(Order.created_at.desc()).limit(1))

    if order is None:
        raise AppError(
            status_code=404,
            code="ORDER_NOT_FOUND",
            message="Order was not found for this user.",
        )
    return order


def track_order_for_user(
    db: Session, user: User, order_id: str | None = None
) -> dict[str, Any]:
    order = _load_user_order(db, user, order_id)
    now = datetime.now(UTC)
    effective_status, timeline = compute_effective_status(order, now=now)

    # Persist progressed status for visibility (effective status is always re-derived anyway).
    if order.status != OrderStatus.CANCELLED.value and order.status != effective_status:
        order.status = effective_status
        order.status_updated_at = now
        db.commit()

    eta_remaining: int | None = None
    if effective_status in (OrderStatus.DELIVERED.value, OrderStatus.CANCELLED.value):
        eta_remaining = 0
    elif order.eta_minutes is not None:
        elapsed_min = max(0, int((now - order.created_at).total_seconds() // 60))
        eta_remaining = max(1, order.eta_minutes - elapsed_min)

    return {
        "order_id": str(order.id),
        "restaurant_id": order.restaurant_id,
        "restaurant_name": order.restaurant.name if order.restaurant else None,
        "status": effective_status,
        "total_amount": str(order.total_amount),
        "delivery_address": order.delivery_address_snapshot,
        "eta_minutes_estimate": eta_remaining,
        "can_cancel": effective_status in CANCELLABLE_STATUSES,
        "cancelled_reason": order.cancelled_reason,
        "timeline": timeline,
        "items": [
            {
                "dish_id": item.dish_id,
                "dish_name": item.dish_name_snapshot,
                "quantity": item.quantity,
                "unit_price": str(item.unit_price_snapshot),
                "subtotal": str(item.subtotal),
            }
            for item in order.items
        ],
    }


def cancel_order_for_user(
    db: Session, user: User, order_id: str, reason: str | None = None
) -> dict[str, Any]:
    import uuid

    try:
        parsed_id = uuid.UUID(order_id)
    except ValueError as exc:
        raise AppError(
            status_code=400,
            code="INVALID_ORDER_ID",
            message=f"'{order_id}' is not a valid order ID.",
        ) from exc

    # Lock order row so concurrent cancel/update stays consistent.
    order = db.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.restaurant))
        .where(Order.id == parsed_id, Order.user_id == user.id)
        .with_for_update()
    )
    if order is None:
        raise AppError(
            status_code=404,
            code="ORDER_NOT_FOUND",
            message=f"Order '{order_id}' was not found for this user.",
        )

    now = datetime.now(UTC)
    # Independently compute effective status — NEVER trust a potentially stale stored status!
    effective_status, _ = compute_effective_status(order, now=now)

    if effective_status == OrderStatus.CANCELLED.value:
        raise AppError(
            status_code=409,
            code="ORDER_ALREADY_CANCELLED",
            message="This order has already been cancelled.",
        )
    if effective_status not in CANCELLABLE_STATUSES:
        raise AppError(
            status_code=409,
            code="ORDER_NOT_CANCELLABLE",
            message=(
                f"Order cannot be cancelled because its current status is '{effective_status}'. "
                "Cancellation is allowed only in PLACED or ACCEPTED."
            ),
            details={"effective_status": effective_status},
        )

    order.status = OrderStatus.CANCELLED.value
    order.status_updated_at = now
    order.cancelled_reason = reason.strip() if reason else None
    db.commit()

    _, timeline = compute_effective_status(order, now=now)
    return {
        "order_id": str(order.id),
        "status": order.status,
        "cancelled_reason": order.cancelled_reason,
        "timeline": timeline,
    }
