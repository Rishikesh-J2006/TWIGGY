import os
from datetime import datetime

SIM_SPEED = float(os.getenv("TWIGGY_SIM_SPEED", "1"))

# (status, how many seconds it lasts)
STAGES = [("PLACED", 15), ("ACCEPTED", 30), ("PREPARING", 90), ("OUT_FOR_DELIVERY", 120)]
CANCELLABLE = {"PLACED", "ACCEPTED"}


def status_at(placed_at: datetime, now: datetime, cancelled_at: datetime | None = None,
              speed: float = SIM_SPEED) -> str:
    if cancelled_at is not None:
        return "CANCELLED"
    elapsed = max(0.0, (now - placed_at).total_seconds()) * speed
    limit = 0
    for name, seconds in STAGES:
        limit += seconds
        if elapsed < limit:
            return name
    return "DELIVERED"