"""Validated, user-declared athlete profile for local planning."""

from datetime import date
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


Sport = Literal["road_cycling", "mountain_biking", "running", "strength", "mobility"]
ZoneMetric = Literal["heart_rate_bpm", "power_watts", "pace_seconds_per_km"]
Sensor = Literal["heart_rate", "power_meter", "cadence", "running_dynamics", "sleep_tracking"]


class TrainingZone(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sport: Sport
    metric: ZoneMetric
    name: str = Field(min_length=1, max_length=40)
    minimum: float = Field(ge=0)
    maximum: float = Field(gt=0)
    source: Literal["user_declared"] = "user_declared"
    effective_from: date | None = None

    @model_validator(mode="after")
    def valid_range(self):
        if self.maximum <= self.minimum:
            raise ValueError("El máximo de zona debe superar el mínimo")
        return self


class WeeklyAvailability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weekday: int = Field(ge=0, le=6, description="0=lunes, 6=domingo")
    available_minutes: int = Field(ge=0, le=1440)
    preferred_sports: list[Sport] = Field(default_factory=list, max_length=5)

    @field_validator("preferred_sports")
    @classmethod
    def unique_sports(cls, sports: list[Sport]) -> list[Sport]:
        if len(sports) != len(set(sports)):
            raise ValueError("No repitas disciplinas en un día")
        return sports


class AthleteProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    timezone: str = Field(default="America/Bogota", min_length=1, max_length=100)
    unit_system: Literal["metric", "imperial"] = "metric"
    goal: str | None = Field(default=None, min_length=1, max_length=500)
    ftp_watts: int | None = Field(default=None, ge=1, le=3000)
    max_heart_rate_bpm: int | None = Field(default=None, ge=30, le=260)
    sensors: list[Sensor] = Field(default_factory=list, max_length=5)
    zones: list[TrainingZone] = Field(default_factory=list, max_length=50)
    availability: list[WeeklyAvailability] = Field(default_factory=list, max_length=7)

    @field_validator("sensors")
    @classmethod
    def unique_sensors(cls, sensors: list[Sensor]) -> list[Sensor]:
        if len(sensors) != len(set(sensors)):
            raise ValueError("No repitas sensores")
        return sensors

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Zona horaria desconocida") from exc
        return value

    @model_validator(mode="after")
    def unique_and_non_overlapping(self):
        weekdays = [entry.weekday for entry in self.availability]
        if len(weekdays) != len(set(weekdays)):
            raise ValueError("Solo puede existir una disponibilidad por día")

        grouped: dict[tuple[str, str], list[TrainingZone]] = {}
        for zone in self.zones:
            grouped.setdefault((zone.sport, zone.metric), []).append(zone)
        for zones in grouped.values():
            ordered = sorted(zones, key=lambda zone: zone.minimum)
            if any(current.minimum < previous.maximum for previous, current in zip(ordered, ordered[1:])):
                raise ValueError("Las zonas de una disciplina y métrica no pueden solaparse")
        return self
