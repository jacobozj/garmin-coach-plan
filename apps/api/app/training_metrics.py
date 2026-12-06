"""Traceable activity, plan, and manual execution metrics from local storage.

This module aggregates only values already stored by Garmin activity summaries or
manually marked plan sessions. It does not infer sensor values or executed strength
sets from planned exercises.
"""

from datetime import date
from math import isfinite
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .persistence.models import Activity, ExerciseExecutionLog, PlannedSession


DISCIPLINE_SPORTS = {
    "road_biking": {"road_biking", "cycling"},
    "mountain_biking": {"mountain_biking"},
    "running": {"running", "trail_running", "treadmill_running"},
    "strength_training": {"strength", "strength_training"},
    "stretching": {"mobility", "stretching"},
}


def _valid_nonnegative(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return isfinite(value) and value >= 0
    except OverflowError:
        return False


def _metric(value: float | None, count: int, total: int, unit: str, source: str) -> dict[str, Any]:
    return {
        "value": value,
        "unit": unit,
        "sample_count": count,
        "eligible_count": total,
        "coverage_percent": round(100 * count / total, 1) if total else 0.0,
        "source": source,
    }


def training_metrics(
    db: Session,
    account_id: str,
    start_date: date,
    end_date: date,
    activity_source: str = "garmin",
) -> dict[str, Any]:
    """Aggregate cached activity, manual execution, and plan metrics for a period."""
    rows = db.scalars(select(Activity).where(
        Activity.account_id == account_id,
        Activity.local_date >= start_date,
        Activity.local_date <= end_date,
    )).all()

    disciplines: dict[str, dict[str, Any]] = {}
    summary_source = "synthetic_fixture" if activity_source == "synthetic" else "garmin_activity_summary"
    derived_source = (
        "derived_from_synthetic_fixture" if activity_source == "synthetic"
        else "derived_from_garmin_activity_summary"
    )
    for discipline, sport_types in DISCIPLINE_SPORTS.items():
        activities = [row for row in rows if row.sport in sport_types]
        count = len(activities)
        duration_values = [row.duration_s for row in activities if _valid_nonnegative(row.duration_s)]
        distance_values = [row.distance_m for row in activities if _valid_nonnegative(row.distance_m)]
        duration_total = sum(duration_values) if duration_values else None
        distance_total = sum(distance_values) if distance_values else None

        metric_data: dict[str, Any] = {
            "activity_count": count,
            "duration_seconds": _metric(duration_total, len(duration_values), count, "s", summary_source),
            "distance_meters": _metric(distance_total, len(distance_values), count, "m", summary_source),
        }

        if discipline == "running":
            pace_rows = [
                row for row in activities
                if _valid_nonnegative(row.duration_s) and row.duration_s > 0
                and _valid_nonnegative(row.distance_m) and row.distance_m > 0
            ]
            pace = (
                round(sum(row.duration_s for row in pace_rows) * 1000
                      / sum(row.distance_m for row in pace_rows), 1)
                if pace_rows else None
            )
            metric_data["recorded_duration_pace_seconds_per_km"] = {
                **_metric(pace, len(pace_rows), count, "s/km", derived_source),
                "basis": "recorded_duration_over_recorded_distance",
                "interpretation": "Ritmo derivado de la duración registrada; no representa ritmo en movimiento.",
            }

        if discipline == "strength_training":
            execution_rows = db.scalars(select(ExerciseExecutionLog).where(
                ExerciseExecutionLog.account_id == account_id,
                ExerciseExecutionLog.sport == "strength",
                ExerciseExecutionLog.local_date >= start_date,
                ExerciseExecutionLog.local_date <= end_date,
            )).all()
            sets = [set_row for row in execution_rows for exercise in row.exercises_json
                    for set_row in exercise.get("sets", [])]
            measured_sets = [set_row for set_row in sets
                             if _valid_nonnegative(set_row.get("load_kg"))
                             and _valid_nonnegative(set_row.get("repetitions"))
                             and set_row.get("repetitions", 0) >= 1]
            tonnage = (sum(item["load_kg"] * item["repetitions"] for item in measured_sets)
                       if measured_sets else None)
            execution_source = "manual_execution_log"
            metric_data["execution_session_count"] = {
                **_metric(len(execution_rows), len(execution_rows), len(execution_rows),
                          "sessions", execution_source),
                "basis": "count_of_manual_strength_execution_logs",
            }
            metric_data["executed_set_count"] = {
                **_metric(len(sets), len(sets), len(sets), "sets", execution_source),
                "basis": "count_of_sets_in_manual_strength_execution_logs",
            }
            metric_data["executed_set_volume"] = {
                **_metric(tonnage, len(measured_sets), len(sets), "kg_repetitions", execution_source),
                "available": bool(measured_sets),
                "basis": "sum_of_load_kg_times_repetitions_for_sets_with_both_values",
                **({} if measured_sets else {"reason": "No hay series con carga y repeticiones registradas."}),
            }

        if discipline == "stretching":
            execution_rows = db.scalars(select(ExerciseExecutionLog).where(
                ExerciseExecutionLog.account_id == account_id,
                ExerciseExecutionLog.sport == "mobility",
                ExerciseExecutionLog.local_date >= start_date,
                ExerciseExecutionLog.local_date <= end_date,
            )).all()
            exercises = [exercise for row in execution_rows for exercise in row.exercises_json]
            duration_values = [exercise["duration_seconds"] for exercise in exercises
                               if _valid_nonnegative(exercise.get("duration_seconds"))]
            execution_source = "manual_execution_log"
            metric_data["execution_session_count"] = {
                **_metric(len(execution_rows), len(execution_rows), len(execution_rows),
                          "sessions", execution_source),
                "basis": "count_of_manual_mobility_execution_logs",
            }
            metric_data["execution_exercise_count"] = {
                **_metric(len(exercises), len(exercises), len(exercises), "exercises", execution_source),
                "basis": "count_of_exercises_in_manual_mobility_execution_logs",
            }
            metric_data["execution_duration_seconds"] = {
                **_metric(sum(duration_values) if duration_values else None,
                          len(duration_values), len(exercises), "s", execution_source),
                "basis": "sum_of_recorded_manual_mobility_exercise_durations",
            }
            plan_rows = db.scalars(select(PlannedSession).where(
                PlannedSession.account_id == account_id,
                PlannedSession.sport == "mobility",
                PlannedSession.local_date >= start_date,
                PlannedSession.local_date <= end_date,
                PlannedSession.status.in_(("planned", "completed")),
            )).all()
            eligible = len(plan_rows)
            completed = sum(row.status == "completed" for row in plan_rows)
            metric_data["plan_adherence"] = {
                "completed_sessions": completed,
                "eligible_sessions": eligible,
                "percent": round(100 * completed / eligible, 1) if eligible else None,
                "unit": "percent",
                "source": "manually_marked_planned_sessions",
            }

        disciplines[discipline] = metric_data

    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "activity_count": len(rows),
        "disciplines": disciplines,
    }
