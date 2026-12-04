"""Validated local training plans and planned sessions; no Garmin writes."""

from datetime import date, time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .athlete_profile import Sport


PlanStatus = Literal["draft", "planned"]
SessionStatus = Literal["draft", "planned", "rest", "postponed", "completed"]


class PlanCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    goal: str | None = Field(default=None, min_length=1, max_length=500)
    start_date: date
    end_date: date
    status: PlanStatus = "draft"

    @model_validator(mode="after")
    def valid_dates(self):
        if self.end_date < self.start_date:
            raise ValueError("La fecha final del plan no puede ser anterior a la inicial")
        return self


class PlanUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    goal: str | None = Field(default=None, min_length=1, max_length=500)
    start_date: date | None = None
    end_date: date | None = None
    status: PlanStatus | None = None

    @model_validator(mode="after")
    def required_fields_cannot_be_null(self):
        for field in ("name", "start_date", "end_date", "status"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} no puede ser null")
        return self


class PlannedSessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=120)
    sport: Sport | None = None
    local_date: date
    start_time: time | None = None
    duration_minutes: int | None = Field(default=None, ge=1, le=1440)
    status: SessionStatus = "draft"
    notes: str | None = Field(default=None, min_length=1, max_length=2000)
    matched_activity_id: str | None = Field(default=None, min_length=1, max_length=128)
    workout_id: str | None = Field(default=None, min_length=1, max_length=36)

    @model_validator(mode="after")
    def compatible_status(self):
        if self.status == "rest" and self.sport is not None:
            raise ValueError("Una sesión de descanso no tiene disciplina")
        if self.status != "rest" and self.sport is None:
            raise ValueError("La disciplina es obligatoria salvo para descanso")
        if self.matched_activity_id is not None and self.status != "completed":
            raise ValueError("Solo una sesión realizada puede vincular una actividad")
        return self


class PlannedSessionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=120)
    sport: Sport | None = None
    local_date: date | None = None
    start_time: time | None = None
    duration_minutes: int | None = Field(default=None, ge=1, le=1440)
    status: SessionStatus | None = None
    notes: str | None = Field(default=None, min_length=1, max_length=2000)
    matched_activity_id: str | None = Field(default=None, min_length=1, max_length=128)
    workout_id: str | None = Field(default=None, min_length=1, max_length=36)

    @model_validator(mode="after")
    def required_fields_cannot_be_null(self):
        for field in ("title", "local_date", "status"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} no puede ser null")
        return self
