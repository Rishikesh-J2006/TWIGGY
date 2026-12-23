import asyncio
import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlmodel import Session

from app import orders
from app.auth import get_current_user
from app.db import engine
from app.models import User

router = APIRouter()
MAX_WATCH_SECONDS = 600


def open_session() -> Session:
    return Session(engine)


def _view(user_id: int, order_id: int) -> dict:
    with open_session() as s:
        return orders.track_order(s, s.get(User, user_id), order_id)


async def _watch(user_id: int, order_id: int):
    last, waited = None, 0
    while waited <= MAX_WATCH_SECONDS:
        view = _view(user_id, order_id)
        if view["status"] != last:
            last = view["status"]
            yield f"event: status\ndata: {json.dumps(view)}\n\n"
        if last in ("DELIVERED", "CANCELLED"):
            return
        yield ": keep-alive\n\n"
        await asyncio.sleep(2)
        waited += 2


@router.get("/api/orders/{order_id}/events")
def order_events(order_id: int, user: User = Depends(get_current_user)):
    _view(user.id, order_id)  # 404 unless it is this user's order
    return StreamingResponse(_watch(user.id, order_id), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})