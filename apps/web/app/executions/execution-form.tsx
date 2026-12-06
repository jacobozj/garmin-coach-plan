"use client";

import { useState } from "react";
import { saveExerciseExecution } from "../actions";
import type { Activity, ExecutionExercise, ExerciseExecution } from "../api";

type DraftSet = { repetitions: string; load_kg: string; notes: string };
type DraftExercise = {
  name: string;
  body_region: string;
  duration_seconds: string;
  notes: string;
  sets: DraftSet[];
};

function draft(exercise?: ExecutionExercise): DraftExercise {
  return {
    name: exercise?.name ?? "",
    body_region: exercise?.body_region ?? "",
    duration_seconds: exercise?.duration_seconds == null ? "" : String(exercise.duration_seconds),
    notes: exercise?.notes ?? "",
    sets: (exercise?.sets ?? [{ repetitions: null, load_kg: null, notes: null }]).map((set) => ({
      repetitions: set.repetitions == null ? "" : String(set.repetitions),
      load_kg: set.load_kg == null ? "" : String(set.load_kg),
      notes: set.notes ?? "",
    })),
  };
}

function optionalNumber(value: string, integer: boolean) {
  if (!value.trim()) return null;
  const number = Number(value);
  return Number.isFinite(number) ? integer ? Math.trunc(number) : number : null;
}

export function ExecutionForm({
  execution,
  plannedSessions,
  activities,
}: {
  execution?: ExerciseExecution;
  plannedSessions: { id: string; sport: "strength" | "mobility"; title: string; local_date: string }[];
  activities: Activity[];
}) {
  const [sport, setSport] = useState<"strength" | "mobility">(execution?.sport ?? "strength");
  const [linkType, setLinkType] = useState<"none" | "plan" | "activity">(
    execution?.planned_session_id ? "plan" : execution?.activity_external_id ? "activity" : "none",
  );
  const [exercises, setExercises] = useState<DraftExercise[]>(
    execution?.exercises.map((exercise) => draft(exercise)) ?? [draft()],
  );
  const serialized = exercises.map((exercise, ordinal) => ({
    ordinal,
    name: exercise.name,
    body_region: exercise.body_region || null,
    duration_seconds: optionalNumber(exercise.duration_seconds, true),
    notes: exercise.notes || null,
    sets: sport === "strength" ? exercise.sets.map((set) => ({
      repetitions: optionalNumber(set.repetitions, true),
      load_kg: optionalNumber(set.load_kg, false),
      notes: set.notes || null,
    })) : [],
  }));

  const updateExercise = (index: number, change: Partial<DraftExercise>) => setExercises((items) => items.map(
    (item, itemIndex) => itemIndex === index ? { ...item, ...change } : item,
  ));
  const updateSet = (exerciseIndex: number, setIndex: number, change: Partial<DraftSet>) => setExercises((items) => items.map(
    (item, itemIndex) => itemIndex === exerciseIndex ? {
      ...item,
      sets: item.sets.map((set, rowIndex) => rowIndex === setIndex ? { ...set, ...change } : set),
    } : item,
  ));

  return <form action={saveExerciseExecution} className="execution-form">
    {execution ? <input type="hidden" name="execution_id" value={execution.id} /> : null}
    <div className="execution-form-grid">
      <label>Fecha realizada<input type="date" name="local_date" required defaultValue={execution?.local_date ?? new Intl.DateTimeFormat("en-CA", { timeZone: "America/Bogota" }).format(new Date())} /></label>
      <label>Disciplina<select name="sport" value={sport} onChange={(event) => setSport(event.target.value as "strength" | "mobility")}><option value="strength">Fuerza</option><option value="mobility">Movilidad / estiramientos</option></select></label>
    </div>
    <label>Nombre de sesión<input name="title" required maxLength={120} defaultValue={execution?.title ?? ""} placeholder="Ej. Fuerza tren superior" /></label>
    <label>Notas de sesión <span>opcional</span><textarea name="notes" maxLength={2000} rows={2} defaultValue={execution?.notes ?? ""} /></label>
    <fieldset className="execution-links"><legend>Vínculo opcional y explícito</legend><p>El vínculo nunca se infiere. Elige una sesión ya marcada como realizada o una actividad existente.</p>
      <label>Vincular con<select value={linkType} onChange={(event) => setLinkType(event.target.value as "none" | "plan" | "activity")}><option value="none">Sin vínculo</option><option value="plan">Sesión realizada del plan</option><option value="activity">Actividad existente</option></select></label>
      {linkType === "plan" ? <label>Sesión completada<select name="planned_session_id" required defaultValue={execution?.planned_session_id ?? ""}><option value="">Selecciona una sesión</option>{plannedSessions.filter((session) => session.sport === sport).map((session) => <option value={session.id} key={session.id}>{session.local_date} · {session.title}</option>)}</select></label> : null}
      {linkType === "activity" ? <label>Actividad local<select name="activity_external_id" required defaultValue={execution?.activity_external_id ?? ""}><option value="">Selecciona una actividad</option>{activities.filter((activity) => activity.type && ((sport === "strength" && ["strength", "strength_training"].includes(activity.type)) || (sport === "mobility" && ["mobility", "stretching"].includes(activity.type)))).map((activity) => <option value={activity.id} key={activity.id}>{activity.local_date ?? "Fecha sin datos"} · {activity.name}</option>)}</select></label> : null}
    </fieldset>
    <input type="hidden" name="exercises_json" value={JSON.stringify(serialized)} />
    <div className="execution-exercises">
      {exercises.map((exercise, index) => <fieldset className="execution-exercise" key={index}>
        <legend>Ejercicio {index + 1}</legend>
        <label>Nombre<input required maxLength={120} value={exercise.name} onChange={(event) => updateExercise(index, { name: event.target.value })} placeholder={sport === "strength" ? "Ej. Sentadilla" : "Ej. Flexor de cadera"} /></label>
        <div className="execution-form-grid">
          <label>Región corporal <span>opcional</span><input maxLength={80} value={exercise.body_region} onChange={(event) => updateExercise(index, { body_region: event.target.value })} /></label>
          {sport === "mobility" ? <label>Duración (s) <span>opcional</span><input type="number" min="1" max="86400" value={exercise.duration_seconds} onChange={(event) => updateExercise(index, { duration_seconds: event.target.value })} /></label> : null}
        </div>
        {sport === "strength" ? <div className="execution-sets"><h3>Series realizadas</h3>{exercise.sets.map((set, setIndex) => <div className="execution-set" key={setIndex}>
          <strong>Serie {setIndex + 1}</strong>
          <label>Repeticiones <span>opcional</span><input type="number" min="1" max="1000" value={set.repetitions} onChange={(event) => updateSet(index, setIndex, { repetitions: event.target.value })} /></label>
          <label>Carga (kg) <span>opcional</span><input type="number" min="0" max="1000" step="0.5" value={set.load_kg} onChange={(event) => updateSet(index, setIndex, { load_kg: event.target.value })} /></label>
          <button type="button" className="execution-remove" onClick={() => updateExercise(index, { sets: exercise.sets.filter((_, rowIndex) => rowIndex !== setIndex) })} aria-label={`Quitar serie ${setIndex + 1}`}>Quitar</button>
        </div>)}
          <button type="button" className="execution-add" onClick={() => updateExercise(index, { sets: [...exercise.sets, { repetitions: "", load_kg: "", notes: "" }] })}>Añadir serie</button>
        </div> : null}
        <label>Notas del ejercicio <span>opcional</span><textarea maxLength={1000} rows={2} value={exercise.notes} onChange={(event) => updateExercise(index, { notes: event.target.value })} /></label>
        {exercises.length > 1 ? <button type="button" className="execution-remove-exercise" onClick={() => setExercises((items) => items.filter((_, rowIndex) => rowIndex !== index))}>Quitar ejercicio</button> : null}
      </fieldset>)}
    </div>
    <div className="execution-form-actions">
      <button type="button" className="execution-add" onClick={() => setExercises((items) => [...items, draft()])}>Añadir ejercicio</button>
      <button type="submit">{execution ? "Guardar cambios" : "Guardar ejecución"}</button>
    </div>
  </form>;
}
