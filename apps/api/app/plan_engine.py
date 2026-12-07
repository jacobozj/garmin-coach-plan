"""Deterministic, read-only plan proposal engine.

Proposals are conservative calendar drafts based on declared availability and
recent completed-session durations. They never create plans or publish workouts.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import date, timedelta
from statistics import median
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


PLAN_ENGINE_VERSION = "1.0.0"
HISTORY_WINDOW_DAYS = 28
MIN_HISTORY_SESSIONS = 4
MIN_HISTORY_SPAN_DAYS = 14

SPORT_ALIASES = {
    "road_cycling": "road_cycling", "road_biking": "road_cycling", "cycling": "road_cycling",
    "mountain_biking": "mountain_biking", "mountain_biking_cycling": "mountain_biking",
    "running": "running", "trail_running": "running", "treadmill_running": "running",
    "strength": "strength", "strength_training": "strength",
    "mobility": "mobility", "stretching": "mobility",
}


class PlanProposalPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_date: date
    weeks: int = Field(default=1, ge=1, le=4)
    recovery_rest_dates: list[date] = Field(default_factory=list, max_length=28)

    @model_validator(mode="after")
    def recovery_dates_within_preview(self):
        end_date = self.start_date + timedelta(days=self.weeks * 7 - 1)
        if len(self.recovery_rest_dates) != len(set(self.recovery_rest_dates)):
            raise ValueError("No repitas fechas de descanso")
        if any(day < self.start_date or day > end_date for day in self.recovery_rest_dates):
            raise ValueError("Las fechas de descanso deben estar dentro del período de vista previa")
        return self


def _fingerprint(value: dict[str, Any]) -> str:
    serialized = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _parse_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _activity_history(activities: list[dict[str, Any]], start_date: date) -> tuple[list[dict], dict]:
    window_start = start_date - timedelta(days=HISTORY_WINDOW_DAYS)
    valid = []
    for activity in activities:
        local_date = _parse_date(activity.get("local_date"))
        duration = activity.get("duration_seconds")
        sport = SPORT_ALIASES.get(str(activity.get("sport", "")).strip().lower())
        if local_date is None or not window_start <= local_date < start_date or sport is None:
            continue
        duration_minutes = None
        if (not isinstance(duration, bool) and isinstance(duration, (int, float))
                and math.isfinite(duration) and duration > 0):
            duration_minutes = duration / 60
        valid.append({"local_date": local_date, "sport": sport, "duration_minutes": duration_minutes,
                      "source": activity.get("source", "activity_summary")})
    active_dates = sorted({row["local_date"] for row in valid})
    span_days = (active_dates[-1] - active_dates[0]).days if len(active_dates) > 1 else 0
    sufficient = len(valid) >= MIN_HISTORY_SESSIONS and span_days >= MIN_HISTORY_SPAN_DAYS
    evidence = {
        "window_start": window_start.isoformat(),
        "window_end": (start_date - timedelta(days=1)).isoformat(),
        "session_count": len(valid),
        "active_days": len(active_dates),
        "span_days": span_days,
        "sufficient": sufficient,
        "minimum_sessions": MIN_HISTORY_SESSIONS,
        "minimum_span_days": MIN_HISTORY_SPAN_DAYS,
        "sources": sorted({row["source"] for row in valid}),
    }
    return valid, evidence


def preview_plan_proposal(
    *,
    start_date: date,
    weeks: int,
    profile: dict[str, Any] | None,
    activities: list[dict[str, Any]],
    occupied_dates: set[date] | None = None,
    recovery_rest_dates: set[date] | None = None,
    profile_updated_at: str | None = None,
) -> dict[str, Any]:
    """Build a repeatable calendar proposal without persisting or publishing it."""
    profile = profile or {}
    occupied_dates = occupied_dates or set()
    recovery_rest_dates = recovery_rest_dates or set()
    goal = profile.get("goal")
    availability = {item["weekday"]: item for item in profile.get("availability", [])
                    if isinstance(item, dict) and isinstance(item.get("weekday"), int)}
    history, history_evidence = _activity_history(activities, start_date)
    durations_by_sport: dict[str, list[float]] = {}
    for row in history:
        if row["duration_minutes"] is not None:
            durations_by_sport.setdefault(row["sport"], []).append(row["duration_minutes"])
    history_sports = {row["sport"] for row in history}
    weekly_slot_counts: dict[str, int] = {}
    for slot in availability.values():
        sports = [sport for sport in slot.get("preferred_sports", []) if sport in SPORT_ALIASES.values()]
        candidate = next((sport for sport in sports if durations_by_sport.get(sport)), None)
        if candidate and slot.get("available_minutes", 0) > 0:
            weekly_slot_counts[candidate] = weekly_slot_counts.get(candidate, 0) + 1
    weekly_budgets = {
        sport: sum(durations) / 4
        for sport, durations in ((sport, [row["duration_minutes"] for row in history
                                           if row["sport"] == sport and row["duration_minutes"] is not None])
                                 for sport in durations_by_sport)
    }

    missing_inputs = []
    if not goal:
        missing_inputs.append("declared_goal")
    if not availability:
        missing_inputs.append("weekly_availability")
    if not history_evidence["sufficient"]:
        missing_inputs.append("recent_activity_history")

    normalized_inputs = {
        "start_date": start_date.isoformat(), "weeks": weeks,
        "goal": goal,
        "availability": sorted(availability.values(), key=lambda item: item["weekday"]),
        "history": sorted(
            [{"local_date": row["local_date"].isoformat(), "sport": row["sport"],
              "duration_minutes": round(row["duration_minutes"], 4) if row["duration_minutes"] is not None else None,
              "source": row["source"]}
             for row in history],
            key=lambda row: (row["local_date"], row["sport"], row["duration_minutes"] or 0),
        ),
        "occupied_dates": sorted(day.isoformat() for day in occupied_dates),
        "recovery_rest_dates": sorted(day.isoformat() for day in recovery_rest_dates),
        "profile_updated_at": profile_updated_at,
    }

    calendar = []
    reasons = []
    if not goal:
        reasons.append({"code": "goal_missing", "message": "Declara un objetivo para orientar la propuesta."})
    if not availability:
        reasons.append({"code": "availability_missing", "message": "Declara tu disponibilidad semanal en Perfil."})
    if not history_evidence["sufficient"]:
        reasons.append({
            "code": "history_insufficient",
            "message": (f"Se encontraron {history_evidence['session_count']} sesiones en {history_evidence['span_days']} días de intervalo; "
                        f"se requieren al menos {MIN_HISTORY_SESSIONS} sesiones distribuidas en {MIN_HISTORY_SPAN_DAYS} días."),
        })

    for offset in range(weeks * 7):
        day = start_date + timedelta(days=offset)
        slot = availability.get(day.weekday())
        if day in recovery_rest_dates:
            calendar.append({"date": day.isoformat(), "kind": "rest", "reason_code": "user_recovery_constraint",
                             "reason": "Marcado como descanso por la restricción de recuperación declarada."})
            continue
        if day in occupied_dates:
            calendar.append({"date": day.isoformat(), "kind": "unchanged", "reason_code": "existing_session",
                             "reason": "Ya existe una sesión en esta fecha; la vista previa no la modifica."})
            continue
        if not slot or slot.get("available_minutes", 0) <= 0:
            calendar.append({"date": day.isoformat(), "kind": "rest", "reason_code": "no_availability",
                             "reason": "No hay disponibilidad declarada para este día."})
            continue
        sports = [sport for sport in slot.get("preferred_sports", []) if sport in SPORT_ALIASES.values()]
        sports = list(dict.fromkeys(sports))
        if not sports:
            calendar.append({"date": day.isoformat(), "kind": "needs_input", "reason_code": "sport_preference_missing",
                             "available_minutes": slot["available_minutes"],
                             "reason": "Indica qué disciplina prefieres para este día."})
            missing_inputs.append("preferred_sport")
            continue
        sport = next((candidate for candidate in sports if candidate in history_sports), None)
        if not history_evidence["sufficient"] or not goal or sport is None:
            code = "sport_history_missing" if sport is None and history_evidence["sufficient"] else "needs_more_context"
            calendar.append({"date": day.isoformat(), "kind": "needs_input", "sport": sport or sports[0],
                             "available_minutes": slot["available_minutes"], "duration_minutes": None,
                             "reason_code": code,
                             "reason": (f"No hay historial reciente de {sport or sports[0]}; declara experiencia o registra sesiones."
                                        if code == "sport_history_missing" else
                                        "No se prescribe duración sin un objetivo e historial suficientes."),
                             "evidence": {"preferred_sports": sports, "history_sufficient": history_evidence["sufficient"]}})
            missing_inputs.append("sport_specific_history" if code == "sport_history_missing" else "goal_or_history")
            continue
        if not durations_by_sport.get(sport):
            calendar.append({"date": day.isoformat(), "kind": "needs_input", "sport": sport,
                             "available_minutes": slot["available_minutes"], "duration_minutes": None,
                             "reason_code": "duration_history_missing",
                             "reason": "Hay registros de esta disciplina, pero no una duración realizada que permita proponer minutos.",
                             "evidence": {"recent_samples": len([row for row in history if row["sport"] == sport]),
                                          "sources": sorted({row["source"] for row in history if row["sport"] == sport}),
                                          "preferred_sports": sports}})
            missing_inputs.append("duration_history_missing")
            continue
        observed_median = median(durations_by_sport[sport])
        weekly_budget = weekly_budgets[sport]
        session_budget = weekly_budget / max(1, weekly_slot_counts.get(sport, 1))
        duration = min(slot["available_minutes"], max(1, round(observed_median)), max(1, round(session_budget)))
        calendar.append({
            "date": day.isoformat(), "kind": "session", "sport": sport,
            "duration_minutes": duration, "available_minutes": slot["available_minutes"],
            "reason_code": "matched_recent_history_and_availability",
            "reason": "Duración basada en la mediana reciente de esta disciplina y limitada por tu disponibilidad declarada; revisa antes de añadirla al plan.",
            "evidence": {"recent_samples": len(durations_by_sport[sport]),
                         "sources": sorted({row["source"] for row in history
                                            if row["sport"] == sport and row["duration_minutes"] is not None}),
                         "observed_median_minutes": round(observed_median, 1),
                         "recent_weekly_minutes": round(weekly_budget, 1),
                         "weekly_preferred_slots": weekly_slot_counts.get(sport, 1),
                         "preferred_sports": sports},
        })

    return {
        "engine_version": PLAN_ENGINE_VERSION,
        "status": "ready_for_review" if not missing_inputs else "needs_input",
        "start_date": start_date.isoformat(), "end_date": (start_date + timedelta(days=weeks * 7 - 1)).isoformat(),
        "goal": goal,
        "profile_evidence": {"source": "user_declared", "updated_at": profile_updated_at,
                             "availability": sorted(availability.values(), key=lambda item: item["weekday"])},
        "history": history_evidence,
        "missing_inputs": sorted(set(missing_inputs)),
        "reasons": reasons,
        "calendar": calendar,
        "input_fingerprint": _fingerprint(normalized_inputs),
        "external_effect": False,
        "persisted": False,
    }
