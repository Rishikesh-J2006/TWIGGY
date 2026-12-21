from datetime import datetime
from sqlmodel import Session, select
from app.models import Restaurant, Dish, User
from app.rules import is_safe, normalize_allergens
from app.geo import is_open_now, now_ist

def get_menu(session: Session, restaurant_id: str, user: User, now: datetime | None = None):
    r = session.get(Restaurant, restaurant_id)
    if r is None:
        return None
    avoid = normalize_allergens(user.allergens)
    dishes = session.exec(select(Dish).where(Dish.restaurant_id == r.id)).all()
    safe = [d for d in dishes if is_safe(d, user.diet, avoid)]
    return {
        "restaurant_id": r.id, "name": r.name, "cuisine": r.cuisine, "rating": r.rating,
        "is_open": is_open_now(r.is_open, r.open_hours, now or now_ist()),
        "dishes": [{"dish_id": d.id, "name": d.name, "price": d.price,
                    "spice_level": d.spice_level, "veg_type": d.veg_type,
                    "jain_friendly": d.jain_friendly, "allergens": d.allergens,
                    "prep_minutes": d.prep_minutes, "rating": d.rating} for d in safe],
        "hidden_unsafe_count": len(dishes) - len(safe),  # no description, ever
    }