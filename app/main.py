from fastapi import FastAPI, Depends, Query
from sqlmodel import Session
from app.db import init_db, get_session
from app.search import search_restaurants

app = FastAPI(title="Twiggy Commerce API")

@app.on_event("startup")
def startup():
    init_db()

@app.get("/health")
def health():
    return {"ok": True}

@app.get("/api/restaurants")
def api_search(
    city: str, diet: str = "veg",
    allergens: list[str] = Query(default=[]),
    cuisine: str | None = None, max_price: int | None = None,
    min_rating: float | None = None, max_eta: int | None = None,
    min_spice: int | None = None, session: Session = Depends(get_session),
):
    return search_restaurants(
        session, city=city, diet=diet, allergens=allergens, cuisine=cuisine,
        max_price=max_price, min_rating=min_rating, max_eta=max_eta, min_spice=min_spice)