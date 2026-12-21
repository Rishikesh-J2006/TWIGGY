import math
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
MINUTES_PER_KM = 3
HANDOFF_MINUTES = 5

def now_ist() -> datetime:
    return datetime.now(IST)

def haversine_km(lat1, lng1, lat2, lng2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))

def travel_minutes(distance_km: float) -> int:
    return round(distance_km * MINUTES_PER_KM) + HANDOFF_MINUTES

def eta_minutes(prep_minutes: int, distance_km: float) -> int:
    return prep_minutes + travel_minutes(distance_km)

def is_open_now(is_open: bool, open_hours: str, now: datetime) -> bool:
    if not is_open:
        return False
    try:
        start_s, end_s = open_hours.split("-")
        start = datetime.strptime(start_s.strip(), "%H:%M").time()
        end = datetime.strptime(end_s.strip(), "%H:%M").time()
    except (ValueError, AttributeError):
        return False  # can't read the hours -> treat as closed
    t = now.time()
    if start <= end:
        return start <= t <= end
    return t >= start or t <= end  # overnight, e.g. 18:00-02:00