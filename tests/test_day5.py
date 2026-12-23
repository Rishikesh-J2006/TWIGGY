from datetime import timedelta

from sqlmodel import SQLModel, Session, create_engine, select, func
from sqlmodel.pool import StaticPool

from app import routes_track
from app.auth import utcnow
from app.bootstrap import DEMO_USERS, ensure_seeded
from app.models import Dish, Restaurant, User
from app.order_models import Order
from test_orders import add, make_client, place, preview, user


def test_seeding_is_complete_and_repeatable():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(eng)
    ensure_seeded(eng)
    ensure_seeded(eng)  # twice: must not duplicate anything
    with Session(eng) as s:
        assert s.exec(select(func.count(Restaurant.id))).one() == 120
        assert s.exec(select(func.count(Dish.id))).one() == 3000
        assert s.exec(select(func.count(User.id))).one() == len(DEMO_USERS)


def test_tracking_stream_reports_final_status_and_is_private(monkeypatch):
    c, engine = make_client()
    monkeypatch.setattr(routes_track, "open_session", lambda: Session(engine))
    h = user(c)
    add(c, h, "R1-safe")
    order = place(c, h, preview(c, h).json()["confirmation_id"]).json()
    with Session(engine) as s:  # pretend it was placed 10 minutes ago
        o = s.get(Order, order["order_id"])
        o.placed_at = utcnow() - timedelta(minutes=10)
        s.add(o)
        s.commit()
    r = c.get(f"/api/orders/{order['order_id']}/events", headers=h)
    assert r.status_code == 200 and "event: status" in r.text and "DELIVERED" in r.text
    assert c.get(f"/api/orders/{order['order_id']}/events", headers=user(c)).status_code == 404