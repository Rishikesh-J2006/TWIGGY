from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlmodel import Session

from app import orders
from app.auth import get_current_user
from app.db import get_session
from app.models import User

router = APIRouter()


class PlaceIn(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=100)
    idempotency_key: str | None = Field(default=None, max_length=100)
    confirm_high_value: bool = False


@router.post("/api/orders/preview")
def preview(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return orders.preview_order(session, user)


@router.post("/api/orders")
def place(body: PlaceIn, user: User = Depends(get_current_user),
          session: Session = Depends(get_session)):
    return orders.place_order(session, user, body.confirmation_id, body.idempotency_key,
                              body.confirm_high_value)


@router.get("/api/orders")
def list_all(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return orders.list_orders(session, user)


@router.get("/api/orders/{order_id}")
def track(order_id: int, user: User = Depends(get_current_user),
          session: Session = Depends(get_session)):
    return orders.track_order(session, user, order_id)


@router.post("/api/orders/{order_id}/cancel")
def cancel(order_id: int, user: User = Depends(get_current_user),
           session: Session = Depends(get_session)):
    return orders.cancel_order(session, user, order_id)