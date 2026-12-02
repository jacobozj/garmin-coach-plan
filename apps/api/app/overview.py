"""Cached, sensor-aware activity totals for the local dashboard."""

from datetime import date, timedelta
from math import isfinite

from sqlalchemy import select
from sqlalchemy.orm import Session

from .persistence.models import Activity


def _valid_nonnegative(value: float | None) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and value >= 0


def activity_overview(db: Session, account_id: str, end_date: date, days: int) -> dict:
    start_date = end_date - timedelta(days=days - 1)
    activities = db.execute(select(Activity.sport, Activity.duration_s, Activity.distance_m).where(
        Activity.account_id == account_id,
        Activity.local_date >= start_date,
        Activity.local_date <= end_date,
    )).all()

    groups: dict[str, dict] = {}
    for row in activities:
        sport = row.sport or "unknown"
        group = groups.setdefault(sport, {
            "sport": sport, "activity_count": 0,
            "duration_seconds": None, "duration_count": 0,
            "distance_meters": None, "distance_count": 0,
        })
        group["activity_count"] += 1
        if _valid_nonnegative(row.duration_s):
            group["duration_seconds"] = (group["duration_seconds"] or 0) + row.duration_s
            group["duration_count"] += 1
        if _valid_nonnegative(row.distance_m):
            group["distance_meters"] = (group["distance_meters"] or 0) + row.distance_m
            group["distance_count"] += 1

    return {
        "start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
        "activity_count": len(activities),
        "sports": sorted(groups.values(), key=lambda group: (-group["activity_count"], group["sport"])),
    }
