import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from app.geo import is_open_now, now_ist
from app.models import Dish
from app.rules import allergen_ok, diet_ok, normalize_allergens


def load(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return raw if isinstance(raw, list) else next(v for v in raw.values() if isinstance(v, list))


args = sys.argv[1:]
intent = None
if args and args[0] == "--intent":
    intents = load(sorted((ROOT / "data").glob("*intent*.json"))[0])
    intent = next(i for i in intents if i["id"] == int(args[1]))
    args = args[2:]
words = [w.lower() for w in args]

restaurants = {r["id"]: r for r in load(ROOT / "data" / "restaurants.json")}
dishes = load(ROOT / "data" / "dishes.json")


def as_dish(d):
    al = d.get("allergens")
    return Dish(**{**d, "allergens": None if al is None else [a.strip().lower() for a in al]})


def show(label, rows):
    print(f"{label}: {len(rows)}")
    for d in rows[:3]:
        print("     ", d["id"], d["restaurant_id"], d["name"], d["veg_type"], d["allergens"], d["price"])


def text_of(d):
    return (d["name"] + " " + restaurants[d["restaurant_id"]]["cuisine"]).lower()


matches = [d for d in dishes if all(w in text_of(d) for w in words)]
show("1. matches anywhere in the dataset", matches)
if not intent:
    sys.exit()

p = intent["profile"]
extra = intent.get("expect", {}).get("no_allergen")
extra = [extra] if isinstance(extra, str) else list(extra or [])
avoid = normalize_allergens(list(p.get("allergens", [])) + extra)
print(f"   intent #{intent['id']}: \"{intent['text']}\"")
print(f"   profile: diet={p['diet']} city={p['city']} avoids={sorted(avoid) or 'nothing'}")

in_city = [d for d in matches if restaurants[d["restaurant_id"]]["city"].lower() == p["city"].lower()]
show(f"2. in {p['city']}", in_city)
ok_diet = [d for d in in_city if diet_ok(as_dish(d), p["diet"])]
show(f"3. allowed by diet '{p['diet']}'", ok_diet)
ok_allergen = [d for d in ok_diet if allergen_ok(as_dish(d), avoid)]
show("4. free of the user's allergens", ok_allergen)
now = now_ist()
open_now = [d for d in ok_allergen
            if is_open_now(restaurants[d["restaurant_id"]]["is_open"],
                           restaurants[d["restaurant_id"]]["open_hours"], now)]
show("5. at a restaurant open right now", open_now)
if open_now:
    print("   cheapest price at step 5:", min(d["price"] for d in open_now))