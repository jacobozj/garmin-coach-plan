"""Validated local exercise records for planned strength and mobility sessions."""

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ExerciseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    ordinal: int | None = Field(default=None, ge=0, le=500)
    body_region: str | None = Field(default=None, max_length=80)
    instructions: str | None = Field(default=None, max_length=2000)
    sets: int | None = Field(default=None, ge=1, le=100)
    repetitions: int | None = Field(default=None, ge=1, le=1000)
    load_kg: float | None = Field(default=None, ge=0, le=1000)
    duration_seconds: int | None = Field(default=None, ge=1, le=86400)
    rest_seconds: int | None = Field(default=None, ge=0, le=86400)

class ExerciseUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    ordinal: int | None = Field(default=None, ge=0, le=500)
    body_region: str | None = Field(default=None, max_length=80)
    instructions: str | None = Field(default=None, max_length=2000)
    sets: int | None = Field(default=None, ge=1, le=100)
    repetitions: int | None = Field(default=None, ge=1, le=1000)
    load_kg: float | None = Field(default=None, ge=0, le=1000)
    duration_seconds: int | None = Field(default=None, ge=1, le=86400)
    rest_seconds: int | None = Field(default=None, ge=0, le=86400)

    @model_validator(mode="after")
    def nonempty(self):
        if not self.model_fields_set:
            raise ValueError("Indica al menos un campo para actualizar")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("El nombre no puede ser null")
        return self


class ExerciseReorder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    exercise_ids: list[str] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def unique_ids(self):
        if len(self.exercise_ids) != len(set(self.exercise_ids)):
            raise ValueError("La lista de ejercicios no puede repetir IDs")
        return self
