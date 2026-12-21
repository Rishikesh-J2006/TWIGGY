import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.auth import utcnow
from app.cart import CartError, view_cart, _get_cart, _items
from app.geo import eta_minutes, haversine_km
from app.models import Dish, Restaurant, User
from app.order_models import Confirmation, Order, OrderItem
from app.search import city_center
from app.simulator import CANCELLABLE, status_at

CONFIRM_MINUTES = 5
HIGH_VALUE = 2000


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _fingerprint(view: dict) -> str:
    """A hash of exactly what is in the cart, including current prices."""
    payload = {
        "restaurant": view["restaurant_id"],
        "items": sorted((i["dish_id"], i["quantity"], i["unit_price"]) for i in view["items"]),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _eta_for(session: Session, restaurant: Restaurant, view: dict) -> int:
    same_city = session.exec(select(Restaurant).where(Restaurant.city == restaurant.city)).all()
    lat, lng = city_center(same_city)
    dist = haversine_km(lat, lng, restaurant.lat, restaurant.lng)
    prep = max(session.get(Dish, i["dish_id"]).prep_minutes for i in view["items"])
    return eta_minutes(prep, dist)


def preview_order(session: Session, user: User, now: datetime | None = None) -> dict:
    view = view_cart(session, user, now)
    if not view["items"]:
        raise CartError("cart_empty", "The cart is empty. Add dishes before previewing.")
    if not view["ok"]:
        raise CartError("cart_has_issues", "Cart problems: " + " ".join(view["issues"]))

    restaurant = session.get(Restaurant, view["restaurant_id"])
    eta = _eta_for(session, restaurant, view)
    created = utcnow()
    conf = Confirmation(
        id="cnf_" + secrets.token_urlsafe(16), user_id=user.id,
        fingerprint=_fingerprint(view), restaurant_id=view["restaurant_id"],
        total=view["subtotal"], eta_minutes=eta, created_at=created,
        expires_at=created + timedelta(minutes=CONFIRM_MINUTES))
    session.add(conf)
    session.commit()

    high = view["subtotal"] > HIGH_VALUE
    return {
        "confirmation_id": conf.id,
        "expires_at": conf.expires_at.isoformat(),
        "restaurant_name": view["restaurant_name"],
        "items": view["items"],
        "total": view["subtotal"],
        "eta_minutes": eta,
        "budget": user.budget,
        "over_budget": view["subtotal"] > user.budget,
        "requires_extra_confirmation": high,
        "next_step": ("Show this preview to the user and wait for an explicit yes. "
                      + ("The total is above Rs 2000: ask the user to confirm the amount, then call "
                         "place_order with confirm_high_value=true. " if high else "")
                      + "Then call place_order with this confirmation_id."),
    }


def order_out(session: Session, order: Order, now: datetime | None = None, replayed: bool = False) -> dict:
    now = now or utcnow()
    cancelled = _aware(order.cancelled_at) if order.cancelled_at else None
    status = status_at(_aware(order.placed_at), now, cancelled)
    items = session.exec(select(OrderItem).where(OrderItem.order_id == order.id)).all()
    return {
        "order_id": order.id, "status": status, "restaurant_id": order.restaurant_id,
        "restaurant_name": order.restaurant_name, "total": order.total,
        "eta_minutes": order.eta_minutes, "placed_at": _aware(order.placed_at).isoformat(),
        "can_cancel": status in CANCELLABLE, "already_placed_earlier": replayed,
        "items": [{"dish_id": i.dish_id, "name": i.name, "quantity": i.quantity,
                   "unit_price": i.unit_price} for i in items],
    }


def place_order(session: Session, user: User, confirmation_id: str,
                idempotency_key: str | None = None, confirm_high_value: bool = False,
                now: datetime | None = None) -> dict:
    key = (idempotency_key or confirmation_id)[:100]
    user_id = user.id

    # 1. Retry of an order that already went through -> return it, never order twice.
    prior = session.exec(select(Order).where(Order.user_id == user_id,
                                             Order.idempotency_key == key)).first()
    if prior:
        if prior.confirmation_id != confirmation_id:
            raise CartError("idempotency_conflict",
                            "This idempotency key was already used for a different order.")
        return order_out(session, prior, replayed=True)

    # 2. The confirmation must exist, belong to this user, be unused and unexpired.
    conf = session.get(Confirmation, confirmation_id)
    if conf is None or conf.user_id != user_id:
        raise CartError("invalid_confirmation",
                        "No valid confirmation id. Call preview_order, show it to the user, "
                        "and wait for their yes.")
    if conf.used:
        raise CartError("confirmation_already_used",
                        "This confirmation was already used. Call preview_order again for a new order.")
    if _aware(conf.expires_at) < utcnow():
        raise CartError("confirmation_expired", "The confirmation expired. Call preview_order again.")

    # 3. Re-check everything against the cart as it is NOW.
    view = view_cart(session, user, now)
    if not view["items"] or not view["ok"]:
        raise CartError("cart_has_issues", "Cart problems: " + " ".join(view["issues"] or ["cart is empty"]))
    if _fingerprint(view) != conf.fingerprint:
        raise CartError("cart_changed",
                        "The cart or its prices changed since the preview. Call preview_order again "
                        "and get a fresh yes from the user.")
    if conf.total > HIGH_VALUE and not confirm_high_value:
        raise CartError("high_value_needs_confirmation",
                        f"The total Rs {conf.total} is above Rs {HIGH_VALUE}. Ask the user to confirm "
                        "the amount, then call place_order again with confirm_high_value=true.")

    # 4. Create the order and use up the confirmation in one transaction.
    cart = _get_cart(session, user)
    conf_id = conf.id
    order = Order(user_id=user_id, restaurant_id=conf.restaurant_id,
                  restaurant_name=view["restaurant_name"], confirmation_id=conf_id,
                  idempotency_key=key, total=view["subtotal"], eta_minutes=conf.eta_minutes,
                  placed_at=utcnow())
    try:
        session.add(order)
        session.flush()
        for line in view["items"]:
            session.add(OrderItem(order_id=order.id, dish_id=line["dish_id"], name=line["name"],
                                  unit_price=line["unit_price"], quantity=line["quantity"]))
        conf.used = True
        session.add(conf)
        for ci in _items(session, cart):
            session.delete(ci)
        cart.restaurant_id = None
        session.add(cart)
        session.commit()
    except IntegrityError:  # two requests raced; the database let only one win
        session.rollback()
        dup = session.exec(select(Order).where(Order.confirmation_id == conf_id)).first()
        if dup and dup.user_id == user_id:
            return order_out(session, dup, replayed=True)
        raise CartError("order_failed", "Could not place the order. Please try again.")
    session.refresh(order)
    return order_out(session, order)


def _own_order(session: Session, user: User, order_id: int) -> Order:
    order = session.get(Order, order_id)
    if order is None or order.user_id != user.id:  # same answer for "missing" and "someone else's"
        raise CartError("order_not_found", f"No order with id {order_id}.", 404)
    return order


def track_order(session: Session, user: User, order_id: int, now: datetime | None = None) -> dict:
    return order_out(session, _own_order(session, user, order_id), now)


def list_orders(session: Session, user: User) -> list[dict]:
    rows = session.exec(select(Order).where(Order.user_id == user.id).order_by(Order.id.desc())).all()
    return [order_out(session, o) for o in rows]


def cancel_order(session: Session, user: User, order_id: int, now: datetime | None = None) -> dict:
    order = _own_order(session, user, order_id)
    now = now or utcnow()
    status = status_at(_aware(order.placed_at), now,
                       _aware(order.cancelled_at) if order.cancelled_at else None)
    if status == "CANCELLED":
        return order_out(session, order, now)  # cancelling twice is harmless
    if status not in CANCELLABLE:
        raise CartError("too_late_to_cancel",
                        f"The order is already {status}, so it can no longer be cancelled.")
    order.cancelled_at = now
    session.add(order)
    session.commit()
    session.refresh(order)
    return order_out(session, order, now)