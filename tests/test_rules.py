from app.models import Dish
from app.rules import diet_ok, allergen_ok, is_safe, normalize_allergens

def dish(**kw):
    base = dict(id="D", restaurant_id="R", name="x", veg_type="veg",
                jain_friendly=False, spice_level=3, allergens=[],
                price=100, prep_minutes=10, rating=4.0)
    base.update(kw)
    return Dish(**base)

def test_veg_blocks_nonveg_and_egg():
    assert not diet_ok(dish(veg_type="nonveg"), "veg")
    assert not diet_ok(dish(veg_type="egg"), "veg")

def test_eggetarian_allows_egg_not_nonveg():
    assert diet_ok(dish(veg_type="egg"), "eggetarian")
    assert not diet_ok(dish(veg_type="nonveg"), "eggetarian")

def test_jain_needs_flag():
    assert not diet_ok(dish(jain_friendly=False), "jain")
    assert diet_ok(dish(jain_friendly=True), "jain")

def test_unknown_diet_fails_closed():
    assert not diet_ok(dish(), "keto")

def test_nuts_blocks_peanut_and_tree_nut():
    avoid = normalize_allergens(["nuts"])
    assert not allergen_ok(dish(allergens=["peanut"]), avoid)
    assert not allergen_ok(dish(allergens=["tree_nut"]), avoid)
    assert allergen_ok(dish(allergens=["dairy"]), avoid)

def test_unknown_allergens_unsafe_when_user_has_allergy():
    assert not allergen_ok(dish(allergens=None), {"peanut"})
    assert allergen_ok(dish(allergens=None), set())

def test_veg_dish_with_egg_allergen_still_blocked():
    d = dish(veg_type="veg", allergens=["egg"])
    assert not is_safe(d, "veg", {"egg"})