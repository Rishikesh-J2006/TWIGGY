from datetime import datetime
from sqlmodel import Session, select
from app.models import Restaurant, Dish
from app.rules import is_safe, normalize_allergens
from app.geo import haversine_km, eta_minutes, is_open_now, now_ist


def city_center(restaurants: list[Restaurant]):
    return (sum(r.lat for r in restaurants) / len(restaurants),
            sum(r.lng for r in restaurants) / len(restaurants))


def search_restaurants(
    session: Session, *, city: str, diet: str, allergens: list[str] | None = None,
    cuisine: str | None = None, max_price: int | None = None,
    min_rating: float | None = None, max_eta: int | None = None,
    min_spice: int | None = None, query: str | None = None,
    lat: float | None = None, lng: float | None = None,
    now: datetime | None = None, limit: int = 10, dishes_per_restaurant: int = 3,
) -> dict:
    now = now or now_ist()
    avoid = normalize_allergens(allergens)
    words = (query or "").lower().split()

    in_city = [r for r in session.exec(select(Restaurant)).all()
               if r.city.lower() == city.strip().lower()]
    if not in_city:
        return {"results": [], "reason": f"No restaurants found in city '{city}'."}
    if lat is None or lng is None:
        lat, lng = city_center(in_city)

    open_ones = [r for r in in_city if is_open_now(r.is_open, r.open_hours, now)]
    if cuisine:
        open_ones = [r for r in open_ones if cuisine.lower() in r.cuisine.lower()]
    if min_rating is not None:
        open_ones = [r for r in open_ones if r.rating >= min_rating]

    results = []
    for r in open_ones:
        dist = haversine_km(lat, lng, r.lat, r.lng)
        dishes = session.exec(select(Dish).where(Dish.restaurant_id == r.id)).all()
        good = []
        for d in dishes:
            if not is_safe(d, diet, avoid):
                continue
            if max_price is not None and d.price > max_price:
                continue
            if min_spice is not None and d.spice_level < min_spice:
                continue
            if words:
                text = (d.name + " " + r.cuisine).lower()
                if not all(w in text for w in words):
                    continue
            eta = eta_minutes(d.prep_minutes, dist)
            if max_eta is not None and eta > max_eta:
                continue
            good.append((d, eta))
        if good:
            good.sort(key=lambda x: -x[0].rating)
            results.append({
                "restaurant_id": r.id, "name": r.name, "cuisine": r.cuisine,
                "rating": r.rating, "distance_km": round(dist, 1),
                "matching_dishes": [
                    {"dish_id": d.id, "name": d.name, "price": d.price,
                     "spice_level": d.spice_level, "veg_type": d.veg_type,
                     "rating": d.rating, "eta_minutes": eta}
                    for d, eta in good[:dishes_per_restaurant]],
            })
    results.sort(key=lambda x: -x["matching_dishes"][0]["rating"])
    results = results[:limit]
    if not results:
        return {"results": [], "reason": "No open restaurant has a dish matching all constraints. "
                                         "Try relaxing price, ETA or spice, or a different dish name."}
    return {"results": results}