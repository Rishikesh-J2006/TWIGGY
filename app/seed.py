import json
from collections import Counter
from pathlib import Path
from sqlmodel import SQLModel, Session
from app.db import engine
from app.models import Restaurant, Dish

DATA = Path("data")


def load(name):
    raw = json.loads((DATA / name).read_text(encoding="utf-8"))
    # some datasets wrap the list in a dict
    if isinstance(raw, dict):
        raw = next(v for v in raw.values() if isinstance(v, list))
    return raw


def clean_allergens(a):
    if a is None:
        return None
    return [x.strip().lower() for x in a]


def main():
    tables = [Dish.__table__, Restaurant.__table__]
    SQLModel.metadata.drop_all(engine, tables=tables)
    SQLModel.metadata.create_all(engine)

    restaurants = load("restaurants.json")
    dishes = load("dishes.json")

    with Session(engine) as s:
        for r in restaurants:
            s.add(Restaurant(**r))

        for d in dishes:
            d["allergens"] = clean_allergens(d.get("allergens"))
            s.add(Dish(**d))

        s.commit()

    print(f"{len(restaurants)} restaurants, {len(dishes)} dishes loaded")
    print("veg_type:", Counter(d["veg_type"] for d in dishes))
    print("spice_level:", sorted({d["spice_level"] for d in dishes}))
    print("allergens:", Counter(a for d in dishes for a in (d["allergens"] or [])))
    print("unknown allergens:", sum(d["allergens"] is None for d in dishes))
    print("cities:", Counter(r["city"] for r in restaurants))
    print("closed:", sum(not r["is_open"] for r in restaurants))


if __name__ == "__main__":
    main()