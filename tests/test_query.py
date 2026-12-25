from app.search import search_restaurants
from test_search import NOON, make_session


def test_query_matches_dish_name_words():
    s = make_session()
    out = search_restaurants(s, city="Pune", diet="veg", query="safe", now=NOON)
    assert [d["dish_id"] for d in out["results"][0]["matching_dishes"]] == ["R1-safe"]


def test_all_query_words_must_match_and_safety_still_applies():
    s = make_session()
    assert search_restaurants(s, city="Pune", diet="veg", query="safe zzz", now=NOON)["results"] == []
    out = search_restaurants(s, city="Pune", diet="veg", allergens=["peanut"], query="peanut", now=NOON)
    assert out["results"] == []  # the dish exists but is unsafe for this user, so it never matches