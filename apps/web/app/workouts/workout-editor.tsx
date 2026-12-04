"use client";

import { useState } from "react";
import { saveWorkout } from "../actions";

type Sport = "road_cycling" | "mountain_biking" | "running" | "strength" | "mobility";
type TargetType = "power_watts" | "power_percent_ftp" | "heart_rate_bpm" | "heart_rate_zone" | "pace_seconds_per_km";
type Target = { type: TargetType; minimum: number | null; maximum: number | null; zone_name?: string | null };
export type Step = {
  kind: "warmup" | "interval" | "recovery" | "cooldown" | "open" | "repeat";
  duration_type?: "seconds" | "meters" | "repetitions" | null;
  duration_value?: number | null;
  repeat_count?: number | null;
  steps?: Step[];
  target?: Target | null;
  notes?: string | null;
  category?: string | null;
  exercise_name?: string | null;
};
type Path = number[];

const kindOptions = [
  ["warmup", "Calentamiento"], ["interval", "Intervalo"], ["recovery", "Recuperación"],
  ["cooldown", "Enfriamiento"], ["open", "Paso abierto"], ["repeat", "Bloque repetido"],
] as const;
const durationOptions = [["seconds", "Segundos"], ["meters", "Metros"], ["repetitions", "Repeticiones"]] as const;
const sportOptions: [Sport, string][] = [
  ["road_cycling", "Ciclismo de ruta"], ["mountain_biking", "MTB"], ["running", "Running"],
  ["strength", "Fuerza"], ["mobility", "Movilidad"],
];
const targetOptions: [TargetType, string, Sport[]][] = [
  ["heart_rate_bpm", "Frecuencia cardíaca (lpm)", ["road_cycling", "mountain_biking", "running", "strength", "mobility"]],
  ["heart_rate_zone", "Zona de frecuencia cardíaca", ["road_cycling", "mountain_biking", "running", "strength", "mobility"]],
  ["power_watts", "Potencia (W)", ["road_cycling", "mountain_biking"]],
  ["power_percent_ftp", "% FTP", ["road_cycling", "mountain_biking"]],
  ["pace_seconds_per_km", "Ritmo (s/km)", ["running"]],
];

function leafStep(kind: Step["kind"] = "interval"): Step {
  if (kind === "repeat") {
    return { kind: "repeat", repeat_count: 4, steps: [leafStep("interval"), leafStep("recovery")] };
  }
  return { kind, duration_type: "seconds", duration_value: null, target: null, notes: "" };
}

function updateListAtPath(steps: Step[], path: Path, update: (items: Step[]) => Step[]): Step[] {
  if (path.length === 0) return update(steps);
  const [index, ...tail] = path;
  return steps.map((step, current) => current === index
    ? { ...step, steps: updateListAtPath(step.steps ?? [], tail, update) }
    : step);
}

function labelFor(path: Path) {
  return `Paso ${path.map((index) => index + 1).join(".")}`;
}

export function WorkoutEditor({
  workoutId,
  initialName,
  initialSport,
  initialSteps,
}: {
  workoutId: string;
  initialName: string;
  initialSport: Sport;
  initialSteps: Step[];
}) {
  const [name, setName] = useState(initialName);
  const [sport, setSport] = useState<Sport>(initialSport);
  const [steps, setSteps] = useState(initialSteps.length ? initialSteps : [leafStep("warmup")]);

  function updateStep(path: Path, update: (step: Step) => Step) {
    setSteps((current) => updateListAtPath(current, path.slice(0, -1), (items) =>
      items.map((step, index) => index === path[path.length - 1] ? update(step) : step)));
  }

  function addStep(parentPath: Path, kind: Step["kind"] = "interval") {
    setSteps((current) => updateListAtPath(current, parentPath, (items) => [...items, leafStep(kind)]));
  }

  function removeStep(path: Path) {
    setSteps((current) => updateListAtPath(current, path.slice(0, -1), (items) =>
      items.length > 1 ? items.filter((_, index) => index !== path[path.length - 1]) : items));
  }

  function moveStep(path: Path, direction: -1 | 1) {
    setSteps((current) => updateListAtPath(current, path.slice(0, -1), (items) => {
      const from = path[path.length - 1];
      const to = from + direction;
      if (to < 0 || to >= items.length) return items;
      const next = [...items];
      [next[from], next[to]] = [next[to], next[from]];
      return next;
    }));
  }

  function renderList(items: Step[], parentPath: Path = []): React.ReactNode {
    return items.map((step, index) => {
      const path = [...parentPath, index];
      const label = labelFor(path);
      const isRepeat = step.kind === "repeat";
      const compatibleTargets = targetOptions.filter(([, , allowed]) => allowed.includes(sport));
      const selectedTargetOption = step.target ? targetOptions.find(([value]) => value === step.target?.type) : undefined;
      const targetChoices = selectedTargetOption && !compatibleTargets.some(([value]) => value === selectedTargetOption[0])
        ? [...compatibleTargets, selectedTargetOption]
        : compatibleTargets;
      return <li className="guided-step" key={path.join("-")}>
        <div className="guided-step-heading"><strong>{label}</strong><div className="guided-step-order">
          <button type="button" aria-label={`Mover ${label} arriba`} onClick={() => moveStep(path, -1)} disabled={index === 0}>↑</button>
          <button type="button" aria-label={`Mover ${label} abajo`} onClick={() => moveStep(path, 1)} disabled={index === items.length - 1}>↓</button>
          <button type="button" aria-label={`Quitar ${label}`} onClick={() => removeStep(path)} disabled={items.length === 1}>Quitar</button>
        </div></div>
        <label>Tipo de paso<select aria-label={`Tipo ${label}`} value={step.kind} onChange={(event) => {
          const kind = event.target.value as Step["kind"];
          updateStep(path, () => leafStep(kind));
        }}>{kindOptions.map(([value, text]) => <option value={value} key={value}>{text}</option>)}</select></label>
        {isRepeat ? <>
          <label>Repeticiones del bloque<input aria-label={`Repeticiones ${label}`} type="number" min="2" max="100" value={step.repeat_count ?? 2} onChange={(event) => updateStep(path, (item) => ({ ...item, repeat_count: Number(event.target.value) || 2 }))} /></label>
          <ol className="guided-step-list guided-step-nested">{renderList(step.steps ?? [], path)}</ol>
          <button className="guided-add-nested" type="button" onClick={() => addStep(path)}>Añadir paso al bloque {path.map((index) => index + 1).join(".")}</button>
        </> : <>
          {step.kind !== "open" ? <div className="guided-duration-grid">
            <label>Unidad<select aria-label={`Unidad ${label}`} value={step.duration_type ?? "seconds"} onChange={(event) => updateStep(path, (item) => ({ ...item, duration_type: event.target.value as Step["duration_type"], duration_value: item.duration_value ?? 300 }))}>{durationOptions.map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select></label>
          <label>{step.duration_type === "meters" ? "Distancia (m)" : step.duration_type === "repetitions" ? "Cantidad" : "Duración (s)"}<input aria-label={`Valor ${label}`} type="number" required min="1" step="1" value={step.duration_value ?? ""} onChange={(event) => updateStep(path, (item) => ({ ...item, duration_value: event.target.value === "" ? null : Number(event.target.value) }))} /></label>
          </div> : <div className="guided-duration-grid"><label>Unidad<select aria-label={`Unidad ${label}`} value={step.duration_type ?? ""} onChange={(event) => updateStep(path, (item) => ({ ...item, duration_type: (event.target.value || null) as Step["duration_type"], duration_value: event.target.value ? item.duration_value ?? 300 : null }))}><option value="">Sin duración</option>{durationOptions.map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select></label>{step.duration_type ? <label>Valor<input aria-label={`Valor ${label}`} type="number" min="1" step="1" value={step.duration_value ?? ""} onChange={(event) => updateStep(path, (item) => ({ ...item, duration_value: event.target.value === "" ? null : Number(event.target.value) }))} /></label> : <span className="guided-field-hint">Paso abierto</span>}</div>}
          <label>Objetivo<select aria-label={`Objetivo ${label}`} value={step.target?.type ?? ""} onChange={(event) => {
            const type = event.target.value as TargetType | "";
            updateStep(path, (item) => ({ ...item, target: type ? { type, minimum: null, maximum: null, ...(type === "heart_rate_zone" ? { zone_name: "" } : {}) } : null }));
          }}><option value="">Sin objetivo</option>{targetChoices.map(([value, text, allowed]) => <option key={value} value={value}>{text}{allowed.includes(sport) ? "" : " · incompatible con la disciplina"}</option>)}</select></label>
          {step.target && selectedTargetOption && !selectedTargetOption[2].includes(sport) ? <p className="guided-field-hint" role="alert">Este objetivo no está disponible para {sportOptions.find(([value]) => value === sport)?.[1]}. Cámbialo o quítalo.</p> : null}
          {step.target ? <div className="guided-target-grid"><label>Mínimo<input aria-label={`Objetivo mínimo ${label}`} type="number" required min="1" max={step.target.maximum ?? undefined} step="1" value={step.target.minimum ?? ""} onChange={(event) => updateStep(path, (item) => ({ ...item, target: item.target ? { ...item.target, minimum: event.target.value === "" ? null : Number(event.target.value) } : null }))} /></label><label>Máximo<input aria-label={`Objetivo máximo ${label}`} type="number" required min={step.target.minimum ?? 1} step="1" value={step.target.maximum ?? ""} onChange={(event) => updateStep(path, (item) => ({ ...item, target: item.target ? { ...item.target, maximum: event.target.value === "" ? null : Number(event.target.value) } : null }))} /></label>{step.target.type === "heart_rate_zone" ? <label>Zona<input aria-label={`Zona ${label}`} required value={step.target.zone_name ?? ""} onChange={(event) => updateStep(path, (item) => ({ ...item, target: item.target ? { ...item.target, zone_name: event.target.value } : null }))} placeholder="Z2" /></label> : null}</div> : null}
          {sport === "strength" && step.kind === "interval" ? <div className="guided-strength-grid"><label>Categoría Garmin<input aria-label={`Categoría ${label}`} required value={step.category ?? ""} onChange={(event) => updateStep(path, (item) => ({ ...item, category: event.target.value.toUpperCase() }))} placeholder="SQUAT" /></label><label>Ejercicio Garmin<input aria-label={`Ejercicio ${label}`} required value={step.exercise_name ?? ""} onChange={(event) => updateStep(path, (item) => ({ ...item, exercise_name: event.target.value.toUpperCase() }))} placeholder="BARBELL_SQUAT" /></label></div> : null}
          <label>Notas<textarea aria-label={`Notas ${label}`} required={step.kind === "open" && !step.duration_type && !step.target} rows={2} maxLength={500} value={step.notes ?? ""} onChange={(event) => updateStep(path, (item) => ({ ...item, notes: event.target.value }))} placeholder="Indicaciones opcionales" /></label>
          {step.kind === "open" && !step.duration_type && !step.target && !step.notes ? <p className="guided-field-hint">Añade una nota, duración u objetivo al paso abierto.</p> : null}
        </>}
      </li>;
    });
  }

  return <form action={saveWorkout} className="workout-form guided-workout-form">
    <input type="hidden" name="workout_id" value={workoutId} />
    <input type="hidden" name="steps_json" value={JSON.stringify(steps)} />
    <label>Nombre<input name="name" required maxLength={120} value={name} onChange={(event) => setName(event.target.value)} placeholder="Ej. 4 × 4 min a umbral" /></label>
    <label>Disciplina<select name="sport" value={sport} onChange={(event) => setSport(event.target.value as Sport)}>{sportOptions.map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label>
    <fieldset className="guided-editor-fieldset"><legend>Pasos del workout</legend><ol className="guided-step-list">{renderList(steps)}</ol>
      <button type="button" className="guided-add-step" onClick={() => setSteps((current) => [...current, leafStep()])}>Añadir paso</button>
    </fieldset>
    <p className="workout-hint">La duración no se estima a partir de distancia o repeticiones. El preview refleja la última revisión guardada; guarda para actualizarlo. Los targets deben venir de tus propios datos o preferencias.</p>
    <div className="workout-actions"><button type="submit">{workoutId ? "Guardar revisión" : "Crear workout"}</button></div>
  </form>;
}
