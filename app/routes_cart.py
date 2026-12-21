from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlmodel import Session

from app.auth import get_current_user
from app.db import get_session
from app.models import User
from app import cart as cart_logic

router = APIRouter()


class AddIn(BaseModel):
    dish_id: str
    quantity: int = 1
    replace: bool = False


@router.get("/api/cart")
def get_cart(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return cart_logic.view_cart(session, user)


@router.post("/api/cart/items")
def add_to_cart(body: AddIn, user: User = Depends(get_current_user),
                session: Session = Depends(get_session)):
    return cart_logic.add_item(session, user, body.dish_id, body.quantity, body.replace)


@router.delete("/api/cart")
def clear(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return cart_logic.clear_cart(session, user)