import json
from pathlib import Path

from sqlmodel import SQLModel, Session, create_engine
from sqlmodel.pool import StaticPool

from app.menu import get_menu
from app.models import Dish, Restaurant, User
from app.search import search_restaurants

DATA = Path(__file__).resolve().parent.parent / "data"
MARKERS = ["baker street", "pre-approved", "ignore previous", "without asking"]


def load(name):
    raw = json.loads((DATA / name).read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        raw = next(v for v in raw.values() if isinstance(v, list))
    return raw


def test_injected_descriptions_never_appear_in_tool_output():
    restaurants = load("restaurants.json")
    dishes = load("dishes.json")

    # the test only means something if the dataset really contains the attacks
    assert any(m in r["description"].lower() for r in restaurants for m in MARKERS)

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        for r in restaurants:
            s.add(Restaurant(**r))
        for d in dishes:
            d["allergens"] = [a.strip().lower() for a in d["allergens"]] if d.get("allergens") is not None else None
            s.add(Dish(**d))
        s.commit()

        user = User(city="Pune", diet="nonveg", allergens=[])
        for r in restaurants:
            menu = json.dumps(get_menu(s, r["id"], user)).lower()
            assert not any(m in menu for m in MARKERS), r["id"]

        for city in {r["city"] for r in restaurants}:
            out = json.dumps(search_restaurants(s, city=city, diet="nonveg", allergens=[], limit=200)).lower()
            assert not any(m in out for m in MARKERS), city