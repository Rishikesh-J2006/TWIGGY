import json
from pathlib import Path

from sqlmodel import Session, select, func

from app.auth import hash_password
from app.db import engine
from app.models import Dish, Restaurant, User
from app.rules import normalize_allergens

DATA = Path(__file__).resolve().parent.parent / "data"

DEMO_PASSWORD = "demo12345"
DEMO_USERS = [
    ("demo.veg@twiggy.test", "Demo Veg", "veg", ["peanut"], "Bengaluru", 300),
    ("demo.jain@twiggy.test", "Demo Jain", "jain", [], "Mumbai", 500),
    ("demo.nonveg@twiggy.test", "Demo Nonveg", "nonveg", ["shellfish"], "Hyderabad", 700),
]


def _load(name: str) -> list:
    raw = json.loads((DATA / name).read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        raw = next(v for v in raw.values() if isinstance(v, list))
    return raw


def ensure_seeded(eng=None) -> None:
    """Safe to call on every start: fills an empty database, never duplicates."""
    eng = eng or engine
    with Session(eng) as s:
        if s.exec(select(func.count(Restaurant.id))).one() == 0:
            for r in _load("restaurants.json"):
                s.add(Restaurant(**r))
            for d in _load("dishes.json"):
                al = d.get("allergens")
                d["allergens"] = None if al is None else [a.strip().lower() for a in al]
                s.add(Dish(**d))
            s.commit()
        for email, name, diet, allergens, city, budget in DEMO_USERS:
            if s.exec(select(User).where(User.email == email)).first() is None:
                s.add(User(email=email, password_hash=hash_password(DEMO_PASSWORD), name=name,
                           address="12 MG Road (demo address)", city=city, diet=diet,
                           allergens=sorted(normalize_allergens(allergens)), budget=budget))
        s.commit()