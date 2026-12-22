from datetime import datetime
from sqlmodel import Session, select

from app.models import Dish, Restaurant, User
from app.cart_models import Cart, CartItem
from app.rules import is_safe, normalize_allergens
from app.geo import is_open_now, now_ist

MAX_QTY = 20


class CartError(Exception):
    """A rule violation with a machine-readable code the agent can act on."""

    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _get_cart(session: Session, user: User) -> Cart:
    cart = session.exec(select(Cart).where(Cart.user_id == user.id)).first()
    if cart is None:
        cart = Cart(user_id=user.id)
        session.add(cart)
        session.commit()
        session.refresh(cart)
    return cart


def _items(session: Session, cart: Cart) -> list[CartItem]:
    return list(session.exec(select(CartItem).where(CartItem.cart_id == cart.id)).all())


def add_item(session: Session, user: User, dish_id: str, quantity: int = 1,
             replace: bool = False, now: datetime | None = None) -> dict:
    if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity < 0 or quantity > MAX_QTY:
        raise CartError("bad_quantity", f"Quantity must be a whole number from 0 to {MAX_QTY}.", 422)

    cart = _get_cart(session, user)
    existing = session.exec(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id)
    ).first()

    # Removing an item never needs safety checks.
    if quantity == 0:
        if not replace:
            raise CartError("bad_quantity", "To remove an item use replace=true with quantity 0.", 422)
        if existing:
            session.delete(existing)
            session.commit()
        if not _items(session, cart):
            cart.restaurant_id = None
            session.add(cart)
            session.commit()
        return view_cart(session, user, now)

    dish = session.get(Dish, dish_id)
    if dish is None:
        raise CartError("dish_not_found", f"No dish with id '{dish_id}'.", 404)
    restaurant = session.get(Restaurant, dish.restaurant_id)
    if restaurant is None:
        raise CartError("dish_not_found", "This dish's restaurant no longer exists.", 404)

    avoid = normalize_allergens(user.allergens)
    if not is_safe(dish, user.diet, avoid):
        raise CartError("not_allowed_for_profile",
                        f"'{dish.name}' conflicts with the user's diet or allergens and cannot be added. "
                        "Suggest a different dish.")
    if not is_open_now(restaurant.is_open, restaurant.open_hours, now or now_ist()):
        raise CartError("restaurant_closed", f"{restaurant.name} is closed right now.")

    if cart.restaurant_id and cart.restaurant_id != dish.restaurant_id and _items(session, cart):
        other = session.get(Restaurant, cart.restaurant_id)
        other_name = other.name if other else cart.restaurant_id
        raise CartError("different_restaurant",
                        f"The cart already has items from {other_name}. A cart holds one restaurant. "
                        "Ask the user whether to switch restaurants. If yes, remove the existing items one by one with add_to_cart(quantity=0, replace=true), then add the new dish.")

    new_qty = quantity if (replace or existing is None) else existing.quantity + quantity
    if new_qty > MAX_QTY:
        raise CartError("too_many", f"At most {MAX_QTY} of one dish per order.", 422)

    if existing:
        existing.quantity = new_qty
        session.add(existing)
    else:
        session.add(CartItem(cart_id=cart.id, dish_id=dish_id, quantity=new_qty))
    cart.restaurant_id = dish.restaurant_id
    session.add(cart)
    session.commit()
    return view_cart(session, user, now)


def clear_cart(session: Session, user: User) -> dict:
    cart = _get_cart(session, user)
    for item in _items(session, cart):
        session.delete(item)
    cart.restaurant_id = None
    session.add(cart)
    session.commit()
    return view_cart(session, user)


def view_cart(session: Session, user: User, now: datetime | None = None) -> dict:
    cart = _get_cart(session, user)
    avoid = normalize_allergens(user.allergens)
    lines, issues, subtotal = [], [], 0

    restaurant = session.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    for ci in _items(session, cart):
        dish = session.get(Dish, ci.dish_id)
        if dish is None:
            issues.append(f"Dish {ci.dish_id} is no longer available.")
            continue
        if not is_safe(dish, user.diet, avoid):
            issues.append(f"'{dish.name}' no longer matches the user's diet or allergens. Remove it.")
        line_total = dish.price * ci.quantity
        subtotal += line_total
        lines.append({"dish_id": dish.id, "name": dish.name, "quantity": ci.quantity,
                      "unit_price": dish.price, "line_total": line_total})

    if restaurant and lines and not is_open_now(restaurant.is_open, restaurant.open_hours, now or now_ist()):
        issues.append(f"{restaurant.name} is closed right now.")

    return {
        "restaurant_id": cart.restaurant_id,
        "restaurant_name": restaurant.name if restaurant else None,
        "items": lines,
        "item_count": sum(l["quantity"] for l in lines),
        "subtotal": subtotal,
        "issues": issues,
        "ok": bool(lines) and not issues,
    }
