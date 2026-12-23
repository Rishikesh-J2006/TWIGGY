from datetime import datetime

from sqlmodel import SQLModel, Field, Column, JSON


class Conversation(SQLModel, table=True):
    id: str = Field(primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    contents: list[str] = Field(default_factory=list, sa_column=Column(JSON))  # raw model JSON, untouched
    state: dict = Field(default_factory=dict, sa_column=Column(JSON))
    updated_at: datetime