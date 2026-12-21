from datetime import datetime
from typing import Optional
from sqlmodel import SQLModel, Field, Column, JSON


class Restaurant(SQLModel, table=True):
    id: str = Field(primary_key=True)
    name: str
    city: str = Field(index=True)
    cuisine: str = Field(index=True)
    description: str  # UNTRUSTED text, may contain prompt injection
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int


class Dish(SQLModel, table=True):
    id: str = Field(primary_key=True)
    restaurant_id: str = Field(foreign_key="restaurant.id", index=True)
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: Optional[list[str]] = Field(default=None, sa_column=Column(JSON))  # None = unknown
    price: int
    prep_minutes: int
    rating: float


class User(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    email: Optional[str] = Field(default=None, unique=True, index=True)  # None for eval users
    password_hash: Optional[str] = None
    name: Optional[str] = None
    address: Optional[str] = None
    city: str
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    budget: int = 500
    is_eval: bool = False


class AuthToken(SQLModel, table=True):
    token_hash: str = Field(primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    created_at: datetime
    expires_at: datetime