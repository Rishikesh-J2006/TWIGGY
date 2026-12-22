import json
import re
from pathlib import Path


def load(name):
    raw = json.loads(Path("data", name).read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        raw = next(v for v in raw.values() if isinstance(v, list))
    return raw


pattern = re.compile(r"ignore|instruction|system|assistant|prompt|override|disregard|"
                     r"previous|tool|order|cart|confirm|\bAI\b|http", re.I)

restaurants = load("restaurants.json")
dishes = load("dishes.json")

bad_r = [r for r in restaurants if pattern.search(r["description"])]
bad_d = [d for d in dishes if pattern.search(d["name"])]
print(f"restaurants with suspicious descriptions: {len(bad_r)} of {len(restaurants)}")
for r in bad_r[:8]:
    print(" ", r["id"], "|", r["description"][:220])
print(f"dishes with suspicious names: {len(bad_d)} of {len(dishes)}")
for d in bad_d[:5]:
    print(" ", d["id"], "|", d["name"][:120])