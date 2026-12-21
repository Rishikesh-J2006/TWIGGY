from datetime import datetime
from typing import Optional

from sqlalchemy import UniqueConstraint
from sqlmodel import SQLModel, Field


class Confirmation(SQLModel, table=True):
    id: str = Field(primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    fingerprint: str
    restaurant_id: str
    total: int
    eta_minutes: int
    created_at: datetime
    expires_at: datetime
    used: bool = False


class Order(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("user_id", "idempotency_key"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    restaurant_id: str
    restaurant_name: str
    confirmation_id: str = Field(unique=True)
    idempotency_key: str
    total: int
    eta_minutes: int
    placed_at: datetime
    cancelled_at: Optional[datetime] = None


class OrderItem(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    order_id: int = Field(foreign_key="order.id", index=True)
    dish_id: str
    name: str
    unit_price: int
    quantity: int