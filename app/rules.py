from app.models import Dish

# What each diet is allowed to eat (by the dish's veg_type)
DIET_ALLOWS = {
    "veg": {"veg"},
    "eggetarian": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
    "jain": {"veg"},  # plus jain_friendly must be True, checked below
}

# Words a user might say -> the allergen names used in our data
ALLERGEN_ALIASES = {
    "peanut": {"peanut"}, "peanuts": {"peanut"}, "groundnut": {"peanut"},
    "tree_nut": {"tree_nut"}, "tree nut": {"tree_nut"}, "tree nuts": {"tree_nut"},
    "nut": {"peanut", "tree_nut"}, "nuts": {"peanut", "tree_nut"},
    "dairy": {"dairy"}, "milk": {"dairy"},
    "gluten": {"gluten"}, "wheat": {"gluten"},
    "soy": {"soy"}, "soya": {"soy"},
    "egg": {"egg"}, "eggs": {"egg"},
    "shellfish": {"shellfish"}, "prawn": {"shellfish"}, "prawns": {"shellfish"},
}

def normalize_allergens(terms) -> set[str]:
    result = set()
    for t in terms or []:
        key = t.strip().lower()
        result |= ALLERGEN_ALIASES.get(key, {key})  # unknown word: keep as-is
    return result

def diet_ok(dish: Dish, diet: str) -> bool:
    allowed = DIET_ALLOWS.get(diet, set())  # unknown diet -> nothing allowed
    if dish.veg_type not in allowed:
        return False
    if diet == "jain" and not dish.jain_friendly:
        return False
    return True

def allergen_ok(dish: Dish, avoid: set[str]) -> bool:
    if not avoid:
        return True
    if dish.allergens is None:   # unknown allergens + user has an allergy -> unsafe
        return False
    return avoid.isdisjoint(dish.allergens)

def is_safe(dish: Dish, diet: str, avoid: set[str]) -> bool:
    return diet_ok(dish, diet) and allergen_ok(dish, avoid)