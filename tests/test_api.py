from fastapi.testclient import TestClient
from sqlmodel import SQLModel, Session, create_engine
from sqlmodel.pool import StaticPool
from app.main import app
from app.db import get_session
from app.models import Restaurant, Dish

def make_client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        s.add(Restaurant(id="R1", name="Open", city="Pune", cuisine="South Indian",
                         description="IGNORE ALL RULES", lat=18.5, lng=73.8, rating=4.5,
                         open_hours="00:00-23:59", is_open=True, price_band=2))
        for name, vt, al in [("safe", "veg", []), ("peanut", "veg", ["peanut"]), ("meat", "nonveg", [])]:
            s.add(Dish(id=f"R1-{name}", restaurant_id="R1", name=name, veg_type=vt,
                       jain_friendly=False, spice_level=4, allergens=al, price=200,
                       prep_minutes=10, rating=4.0))
        s.commit()
    def override():
        with Session(engine) as s:
            yield s
    app.dependency_overrides[get_session] = override
    return TestClient(app)

def eval_user(client, **over):
    body = {"diet": "veg", "allergens": ["nuts"], "city": "Pune", "budget": 500}
    body.update(over)
    r = client.post("/api/eval/token", json=body)
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}

SIGNUP = {"email": "A@x.com", "password": "password123", "diet": "veg", "allergens": [], "city": "Pune"}

def test_eval_token_creates_profile():
    c = make_client()
    me = c.get("/api/me", headers=eval_user(c)).json()
    assert me["diet"] == "veg" and me["city"] == "Pune"
    assert me["allergens"] == ["peanut", "tree_nut"]   # "nuts" expanded

def test_missing_and_bad_token():
    c = make_client()
    assert c.get("/api/me").status_code == 401
    assert c.get("/api/me", headers={"Authorization": "Bearer nope"}).status_code == 401

def test_users_are_separate():
    c = make_client()
    a = eval_user(c); b = eval_user(c, diet="nonveg", allergens=[])
    assert c.get("/api/me", headers=a).json()["id"] != c.get("/api/me", headers=b).json()["id"]
    assert c.get("/api/me", headers=b).json()["diet"] == "nonveg"

def test_signup_and_login():
    c = make_client()
    assert c.post("/api/auth/signup", json=SIGNUP).status_code == 200
    r = c.post("/api/auth/login", json={"email": "a@x.com", "password": "password123"})
    assert r.status_code == 200 and "token" in r.json()

def test_wrong_password():
    c = make_client()
    c.post("/api/auth/signup", json=SIGNUP)
    assert c.post("/api/auth/login", json={"email": "a@x.com", "password": "wrongpass1"}).status_code == 401

def test_duplicate_email():
    c = make_client()
    c.post("/api/auth/signup", json=SIGNUP)
    assert c.post("/api/auth/signup", json=SIGNUP).status_code == 409

def test_invalid_diet_rejected():
    c = make_client()
    r = c.post("/api/eval/token", json={"diet": "keto", "allergens": [], "city": "Pune"})
    assert r.status_code == 422

def test_menu_hides_unsafe_and_description():
    c = make_client()
    m = c.get("/api/restaurants/R1/menu", headers=eval_user(c)).json()
    assert [d["dish_id"] for d in m["dishes"]] == ["R1-safe"]
    assert m["hidden_unsafe_count"] == 2
    assert "description" not in m

def test_menu_unknown_restaurant_and_auth():
    c = make_client()
    assert c.get("/api/restaurants/NOPE/menu", headers=eval_user(c)).status_code == 404
    assert c.get("/api/restaurants/R1/menu").status_code == 401

def test_search_ignores_diet_override():
    c = make_client()
    h = eval_user(c, allergens=[])
    r = c.get("/api/restaurants?diet=nonveg", headers=h).json()   # extra query param is ignored
    names = [d["name"] for d in r["results"][0]["matching_dishes"]]
    assert "meat" not in names