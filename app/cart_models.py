from typing import Optional
from sqlmodel import SQLModel, Field


class Cart(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", unique=True, index=True)
    restaurant_id: Optional[str] = None  # None while the cart is empty


class CartItem(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    cart_id: int = Field(foreign_key="cart.id", index=True)
    dish_id: str = Field(foreign_key="dish.id")
    quantity: int