"""Pure functions for every money calculation. The LLM never does arithmetic on charges."""
import math
from datetime import datetime

import config

FMT = "%Y-%m-%d %H:%M:%S"


def parse(ts: str) -> datetime:
    return datetime.strptime(ts, FMT)


def with_gst(amount: float) -> dict:
    gst = round(amount * config.GST_RATE, 2)
    return {"amount": round(amount, 2), "gst": gst, "total": round(amount + gst, 2)}


def rental_charge(hours: float, hourly_rate: float, daily_rate: float) -> dict:
    hours = max(math.ceil(hours), config.MIN_RENTAL_HOURS)
    days, rest = divmod(hours, 24)
    charge = days * daily_rate + min(rest * hourly_rate, daily_rate)
    return {"billed_hours": hours, **with_gst(charge), "clause": "RW-POL-01 4.1"}


def refund_version(booked_at_utc: str):
    return [v for v in config.REFUND_VERSIONS if booked_at_utc >= v[0]][-1]


def refund_percent(booked_at_utc: str, hours_before_pickup: float):
    _, name, slabs = refund_version(booked_at_utc)
    for min_hours, pct in slabs:
        if hours_before_pickup >= min_hours:
            return pct, name
    return 0, name


def late_fee(minutes_late: float, hourly_rate: float, tier: str) -> dict:
    grace = config.GRACE_MINUTES.get(tier, 0)
    if minutes_late <= 0 or minutes_late <= grace:
        hours = 0
    else:
        hours = math.ceil(minutes_late / 60)
    return {
        "minutes_late": round(max(minutes_late, 0), 1),
        "grace_minutes": grace,
        "hours_charged": hours,
        **with_gst(hours * config.LATE_MULTIPLIER * hourly_rate),
        "clause": "RW-POL-04 1.2, 1.3 and Annexure A",
    }


def battery_fee(vehicle_type: str, pct) -> dict:
    due = vehicle_type.startswith("EV") and pct is not None and pct < config.LOW_BATTERY_BELOW_PCT
    return {"return_battery_pct": pct, **with_gst(config.LOW_BATTERY_FEE if due else 0), "clause": "RW-POL-04 2"}
