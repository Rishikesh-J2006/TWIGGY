from typing import Optional
from sqlmodel import SQLModel, Field, Column, JSON

class Restaurant(SQLModel, table=True):
    id: str = Field(primary_key=True)
    name: str
    city: str = Field(index=True)
    cuisine: str = Field(index=True)
    description: str          # UNTRUSTED text, may contain prompt injection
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