"""Business rules and settings. A policy change should only need an edit here and in policies/."""
import os
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv

load_dotenv()

DB_PATH = os.getenv("DB_PATH", "data/ridewise.db")
IST = timezone(timedelta(hours=5, minutes=30))

GST_RATE = 0.18

# (first booking time in UTC the version applies to, name, [(min hours before pickup, refund %)])
REFUND_VERSIONS = [
    ("0000-00-00 00:00:00", "RW-POL-02 v1", [(24, 100), (6, 50), (0, 0)]),
    ("2026-06-30 18:30:00", "RW-POL-03 v2", [(48, 100), (12, 75), (2, 25), (0, 0)]),
]

LATE_MULTIPLIER = 1.5
GRACE_MINUTES = {"GOLD": 30, "SILVER": 0, "STANDARD": 0}
LOW_BATTERY_BELOW_PCT = 10
LOW_BATTERY_FEE = 150.0
MIN_RENTAL_HOURS = 2

# The provided data is a snapshot. AS_OF (IST, "YYYY-MM-DD HH:MM") is treated as "now".
# Set AS_OF=now to use the real clock.
DEFAULT_AS_OF = "2026-10-10 09:00"


def now_utc() -> datetime:
    value = os.getenv("AS_OF", DEFAULT_AS_OF)
    if value.lower() == "now":
        return datetime.now(timezone.utc).replace(tzinfo=None)
    local = datetime.strptime(value, "%Y-%m-%d %H:%M").replace(tzinfo=IST)
    return local.astimezone(timezone.utc).replace(tzinfo=None)
