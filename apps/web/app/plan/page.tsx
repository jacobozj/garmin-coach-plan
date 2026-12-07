import Link from "next/link";
import { createPlan, createPlannedSession, deleteExercise, deletePlannedSession, saveExercise, updatePlannedSession } from "../actions";
import { apiFetch, type LocalWorkout, type PlanReviewJob, type PlanReviewSchedule, type PlannedExercise, type PlannedSession, type TrainingPlan, type TrainingPlanPage, type TrainingPlanResponse } from "../api";
import { PlanReviewPanel } from "./review-panel";

export const dynamic = "force-dynamic";

const sports = [
  ["road_cycling", "Ruta"], ["mountain_biking", "MTB"], ["running", "Running"],
  ["strength", "Fuerza"], ["mobility", "Movilidad"],
] as const;
const statusNames: Record<PlannedSession["status"], string> = { draft: "Borrador", planned: "Planificada", rest: "Descanso", postponed: "Pospuesta", completed: "Realizada (manual)" };

function isoDate(value: Date) { return value.toISOString().slice(0, 10); }
function addDays(date: string, days: number) { const value = new Date(`${date}T12:00:00Z`); value.setUTCDate(value.getUTCDate() + days); return isoDate(value); }
function mondayFor(value?: string) {
  const candidate = value && /^\d{4}-\d{2}-\d{2}$/.test(value) ? new Date(`${value}T12:00:00Z`) : new Date();
  const weekday = candidate.getUTCDay() || 7;
  candidate.setUTCDate(candidate.getUTCDate() - weekday + 1);
  return isoDate(candidate);
}
function dayLabel(date: string) { return new Intl.DateTimeFormat("es-CO", { weekday: "long", day: "numeric", month: "short", timeZone: "UTC" }).format(new Date(`${date}T12:00:00Z`)); }

function SessionFields({ session, date, workouts }: { session?: PlannedSession; date: string; workouts: LocalWorkout[] }) {
  return <>
    <label>Título<input name="title" required maxLength={120} defaultValue={session?.title ?? ""} placeholder="Ej. Rodaje suave" /></label>
    <div className="plan-form-pair"><label>Disciplina<select name="sport" defaultValue={session?.sport ?? "running"}>{sports.map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label><label>Estado<select name="status" defaultValue={session?.status ?? "planned"}>{Object.entries(statusNames).map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label></div>
    <div className="plan-form-pair"><label>Fecha<input name="local_date" type="date" required defaultValue={session?.local_date ?? date} /></label><label>Hora <span>opcional</span><input name="start_time" type="time" defaultValue={session?.start_time ?? ""} /></label></div>
    <label>Duración en minutos <span>opcional</span><input name="duration_minutes" type="number" min="1" max="1440" defaultValue={session?.duration_minutes ?? ""} /></label>
    <label>Workout estructurado <span>opcional; debe coincidir con la disciplina</span><select name="workout_id" defaultValue={session?.workout_id ?? ""}><option value="">Sin workout vinculado</option>{workouts.map((workout) => <option value={workout.id} key={workout.id}>{workout.name} · {sports.find(([value]) => value === workout.sport)?.[1] ?? workout.sport}</option>)}</select></label>
    <label>Notas <span>opcional</span><textarea name="notes" maxLength={1000} rows={3} defaultValue={session?.notes ?? ""} /></label>
    {session ? <label>Actividad vinculada <span>solo ID confirmado manualmente</span><input name="matched_activity_id" defaultValue={session.matched_activity_id ?? ""} placeholder="Sin vínculo" /></label> : null}
  </>;
}

function ExerciseFields({ exercise }: { exercise?: PlannedExercise }) {
  return <>
    <label>Ejercicio<input name="exercise_name" required maxLength={120} defaultValue={exercise?.name ?? ""} placeholder="Ej. Sentadilla" /></label>
    <label>Región corporal<input name="body_region" maxLength={80} defaultValue={exercise?.body_region ?? ""} placeholder="Opcional" /></label>
    <div className="exercise-number-grid">
      <label>Series<input name="sets" type="number" min="1" max="100" defaultValue={exercise?.sets ?? ""} /></label>
      <label>Repeticiones<input name="repetitions" type="number" min="1" max="1000" defaultValue={exercise?.repetitions ?? ""} /></label>
      <label>Carga (kg)<input name="load_kg" type="number" min="0" max="1000" step="0.5" defaultValue={exercise?.load_kg ?? ""} /></label>
      <label>Duración (s)<input name="duration_seconds" type="number" min="1" max="86400" defaultValue={exercise?.duration_seconds ?? ""} /></label>
      <label>Descanso (s)<input name="rest_seconds" type="number" min="0" max="86400" defaultValue={exercise?.rest_seconds ?? ""} /></label>
    </div>
    <label>Instrucciones<textarea name="instructions" maxLength={2000} rows={2} defaultValue={exercise?.instructions ?? ""} /></label>
  </>;
}

export default async function PlanPage({ searchParams }: { searchParams: Promise<{ start?: string; plan?: string; created?: string; saved?: string; deleted?: string; error?: string; exercise_saved?: string; exercise_deleted?: string; exercise_error?: string; review_created?: string; review_accept?: string; review_reject?: string; review_cancel?: string; schedule_saved?: string; review_error?: string }> }) {
  const params = await searchParams;
  const weekStart = mondayFor(params.start);
  const weekEnd = addDays(weekStart, 6);
  let page: TrainingPlanPage | null = null;
  let activePlan: TrainingPlan | null = null;
  let workouts: LocalWorkout[] = [];
  let reviewSchedule: PlanReviewSchedule | null = null;
  let planReviews: PlanReviewJob[] = [];
  try { workouts = (await apiFetch<{ workouts: LocalWorkout[] }>("/api/workouts")).workouts; } catch { /* workouts remain optional */ }
  try {
    page = await apiFetch<TrainingPlanPage>(`/api/plans?from_date=${weekStart}&to_date=${weekEnd}`);
    const selected = params.plan ?? page.plans[0]?.id;
    if (selected) { const detail = await apiFetch<TrainingPlanResponse>(`/api/plans/${encodeURIComponent(selected)}`); activePlan = { ...detail.plan, sessions: detail.sessions }; }
  } catch { /* explicit state below */ }
  if (activePlan) {
    try {
      const [schedule, reviews] = await Promise.all([
        apiFetch<{ schedule: PlanReviewSchedule }>(`/api/plans/${encodeURIComponent(activePlan.id)}/review-schedule`),
        apiFetch<{ reviews: PlanReviewJob[] }>(`/api/plans/${encodeURIComponent(activePlan.id)}/reviews?limit=5`),
      ]);
      reviewSchedule = schedule.schedule;
      planReviews = reviews.reviews;
    } catch { /* review controls render with the explicit unavailable state below */ }
  }
  const days = Array.from({ length: 7 }, (_, index) => addDays(weekStart, index));
  const sessions = activePlan?.sessions ?? [];
  const exerciseResults = activePlan ? await Promise.all(sessions.filter((session) => session.sport === "strength" || session.sport === "mobility").map(async (session) => {
    try {
      const result = await apiFetch<{ exercises: PlannedExercise[] }>(`/api/plans/${encodeURIComponent(activePlan!.id)}/sessions/${encodeURIComponent(session.id)}/exercises`);
      return [session.id, result.exercises] as const;
    } catch { return [session.id, [] as PlannedExercise[]] as const; }
  })) : [];
  const exerciseMap = new Map(exerciseResults);

  return <main className="shell plan-shell" id="main-content">
    <header className="topbar"><Link className="brand-name" href="/">Garmin Coach</Link><nav className="topbar-nav" aria-label="Navegación principal"><Link href="/workouts">Workouts</Link><Link href="/executions">Ejecuciones</Link><Link href="/profile">Perfil</Link><span className="topbar-tag">Plan local</span></nav></header>
    <section className="plan-heading">
      <div><p className="section-kicker">Planificación manual</p><h1>La semana, antes de rodarla.</h1><p>Organiza sesiones locales sin publicar ni modificar nada en Garmin.</p></div>
      <div className="week-nav"><Link href={`/plan?start=${addDays(weekStart, -7)}${activePlan ? `&plan=${activePlan.id}` : ""}`}>Semana anterior</Link><strong>{dayLabel(weekStart)} — {dayLabel(weekEnd)}</strong><Link href={`/plan?start=${addDays(weekStart, 7)}${activePlan ? `&plan=${activePlan.id}` : ""}`}>Siguiente</Link></div>
    </section>

    {params.created ? <p className="notice" role="status">Plan creado. Ya puedes añadir sesiones.</p> : null}
    {params.saved ? <p className="notice" role="status">Sesión guardada y revisión registrada.</p> : null}
    {params.deleted ? <p className="notice" role="status">Sesión eliminada del plan local.</p> : null}
    {params.exercise_saved ? <p className="notice" role="status">Ejercicio guardado.</p> : null}
    {params.exercise_deleted ? <p className="notice" role="status">Ejercicio eliminado.</p> : null}
    {params.exercise_error ? <p className="notice error" role="alert">No se pudo guardar el ejercicio. Revisa los valores ingresados.</p> : null}
    {params.error ? <p className="notice error" role="alert">No se pudo guardar el cambio. Revisa fechas, duración, disciplina del workout y límites del plan.</p> : null}
    {!page ? <div className="empty-state"><h2>La API no responde</h2><p>Inicia el servidor de Python y vuelve a cargar. El calendario guardado permanece en SQLite.</p></div> : null}

    {page && !activePlan ? <section className="plan-onboarding"><div><h2>Crea tu primer plan local</h2><p>Define un rango amplio; después podrás distribuir y mover sesiones dentro de él.</p></div><form action={createPlan}><input type="hidden" name="week_start" value={weekStart} />
      <label>Nombre<input name="name" required maxLength={120} placeholder="Ej. Base de diciembre" /></label>
      <label>Objetivo<textarea name="goal" rows={3} maxLength={500} /></label>
      <div className="plan-form-pair"><label>Inicio<input name="start_date" type="date" required defaultValue={weekStart} /></label><label>Final<input name="end_date" type="date" required defaultValue={addDays(weekStart, 27)} /></label></div>
      <button type="submit">Crear plan</button>
    </form></section> : null}

    {activePlan ? <>
      <section className="plan-context"><div><span>Plan activo</span><h2>{activePlan.name}</h2><p>{activePlan.goal || "Sin objetivo escrito todavía."}</p></div><dl><div><dt>Revisión</dt><dd>{activePlan.revision}</dd></div><div><dt>Período</dt><dd>{activePlan.start_date} — {activePlan.end_date}</dd></div><div><dt>Fuente</dt><dd>Manual local</dd></div></dl></section>
      {reviewSchedule ? <PlanReviewPanel planId={activePlan.id} weekStart={weekStart} schedule={reviewSchedule} reviews={planReviews} state={Object.keys(params).find((key) => key.startsWith("review_") || key === "schedule_saved")} canReviewWeek={weekStart >= activePlan.start_date && weekEnd <= activePlan.end_date} />
        : <p className="notice">No se pudo cargar el programador de revisiones. Comprueba la API y las migraciones locales.</p>}
      <section className="week-calendar" aria-label="Calendario semanal">
        {days.map((date) => { const daySessions = sessions.filter((session) => session.local_date === date); return <section className="calendar-day" key={date} aria-labelledby={`day-${date}`}>
          <header><h2 id={`day-${date}`}>{dayLabel(date)}</h2><span>{daySessions.length || "Sin"} {daySessions.length === 1 ? "sesión" : "sesiones"}</span></header>
          <div className="day-session-list">{daySessions.map((session) => <article className={`planned-session status-${session.status}`} key={session.id}>
            <div className="session-summary"><span>{sports.find(([value]) => value === session.sport)?.[1]}</span><h3>{session.title}</h3><p>{session.start_time || "Sin hora"}{session.duration_minutes ? ` · ${session.duration_minutes} min` : " · duración abierta"}</p><small>{statusNames[session.status]} · revisión {session.revision}</small>{session.matched_activity_id ? <small>Actividad vinculada manualmente</small> : null}{session.workout_id ? <small><Link href={`/workouts?workout=${encodeURIComponent(session.workout_id)}`}>Abrir workout y preview: {workouts.find((item) => item.id === session.workout_id)?.name ?? "workout vinculado"}</Link></small> : null}</div>
            {(session.sport === "strength" || session.sport === "mobility") ? <section className="exercise-editor" aria-label={`Ejercicios de ${session.title}`}>
              <h4>Rutina local</h4>
              {(exerciseMap.get(session.id) ?? []).map((exercise) => <article className="exercise-row" key={exercise.id}>
                <div><strong>{exercise.ordinal + 1}. {exercise.name}</strong><p>{exercise.sets == null ? "—" : `${exercise.sets} series`}{exercise.repetitions == null ? "" : ` · ${exercise.repetitions} rep`}{exercise.load_kg == null ? "" : ` · ${exercise.load_kg} kg`}{exercise.duration_seconds == null ? "" : ` · ${exercise.duration_seconds} s`}{exercise.rest_seconds == null ? "" : ` · descanso ${exercise.rest_seconds} s`}</p><small>{exercise.body_region ?? "Región sin indicar"}</small></div>
                <details><summary>Editar</summary><form action={saveExercise}><input type="hidden" name="plan_id" value={activePlan!.id} /><input type="hidden" name="session_id" value={session.id} /><input type="hidden" name="exercise_id" value={exercise.id} /><input type="hidden" name="week_start" value={weekStart} /><ExerciseFields exercise={exercise} /><button type="submit">Guardar ejercicio</button></form><form className="delete-session" action={deleteExercise}><input type="hidden" name="plan_id" value={activePlan!.id} /><input type="hidden" name="session_id" value={session.id} /><input type="hidden" name="exercise_id" value={exercise.id} /><input type="hidden" name="week_start" value={weekStart} /><button type="submit">Eliminar ejercicio</button></form></details>
              </article>)}
              <details className="add-exercise"><summary>Añadir ejercicio</summary><form action={saveExercise}><input type="hidden" name="plan_id" value={activePlan!.id} /><input type="hidden" name="session_id" value={session.id} /><input type="hidden" name="week_start" value={weekStart} /><ExerciseFields /><button type="submit">Guardar ejercicio</button></form></details>
            </section> : null}
            <details><summary>Editar sesión</summary><form action={updatePlannedSession}><input type="hidden" name="plan_id" value={activePlan.id} /><input type="hidden" name="session_id" value={session.id} /><input type="hidden" name="week_start" value={weekStart} /><SessionFields session={session} date={date} workouts={workouts} /><button type="submit">Guardar cambios</button></form><form className="delete-session" action={deletePlannedSession}><input type="hidden" name="plan_id" value={activePlan.id} /><input type="hidden" name="session_id" value={session.id} /><input type="hidden" name="week_start" value={weekStart} /><button type="submit">Eliminar del plan</button></form></details>
          </article>)}</div>
          <details className="add-session"><summary>Añadir sesión</summary><form action={createPlannedSession}><input type="hidden" name="plan_id" value={activePlan.id} /><input type="hidden" name="week_start" value={weekStart} /><SessionFields date={date} workouts={workouts} /><button type="submit">Guardar sesión</button></form></details>
        </section>; })}
      </section>
      <p className="plan-footnote">Una sesión no se marca como realizada por coincidencia automática. El vínculo con una actividad siempre requiere confirmación manual.</p>
    </> : null}
    <footer>Planificación local · ninguna acción se envía a Garmin</footer>
  </main>;
}
