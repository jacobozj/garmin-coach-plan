import Link from "next/link";
import { apiFetch, type Activity, type ActivityPage, type ExerciseExecution, type TrainingPlanPage, type TrainingPlanResponse } from "../api";
import { deleteExerciseExecution } from "../actions";
import { ExecutionForm } from "./execution-form";
import "./executions.css";

export const dynamic = "force-dynamic";

const sportNames = { strength: "Fuerza", mobility: "Movilidad / estiramientos" } as const;

function exerciseSummary(exercise: ExerciseExecution["exercises"][number], sport: ExerciseExecution["sport"]) {
  if (sport === "mobility") return exercise.duration_seconds == null ? "Duración sin registrar" : `${exercise.duration_seconds} s`;
  return `${exercise.sets.length} ${exercise.sets.length === 1 ? "serie" : "series"}`;
}

export default async function ExecutionsPage({ searchParams }: { searchParams: Promise<{ saved?: string; deleted?: string; error?: string }> }) {
  const params = await searchParams;
  const [result, activityPage, planPage] = await Promise.all([
    apiFetch<{ executions: ExerciseExecution[] }>("/api/executions").then((value) => value, () => null),
    apiFetch<ActivityPage>("/api/activities?limit=100&offset=0").then((value) => value, () => null),
    apiFetch<TrainingPlanPage>("/api/plans?limit=100").then((value) => value, () => null),
  ]);
  const activities: Activity[] = activityPage?.activities ?? [];
  const plannedSessions = planPage ? (await Promise.all(planPage.plans.map(async (plan) => {
    try {
      const detail = await apiFetch<TrainingPlanResponse>(`/api/plans/${encodeURIComponent(plan.id)}`);
      return detail.sessions.filter((session) => session.status === "completed" && (session.sport === "strength" || session.sport === "mobility")).map((session) => ({
        id: session.id, sport: session.sport as "strength" | "mobility", title: session.title, local_date: session.local_date,
      }));
    } catch { return []; }
  }))).flat() : [];

  return <main className="shell executions-shell" id="main-content">
    <header className="topbar"><Link className="brand-name" href="/">Garmin Coach</Link><nav className="topbar-nav" aria-label="Navegación principal"><Link href="/plan">Plan</Link><Link href="/workouts">Workouts</Link><Link href="/executions" aria-current="page">Ejecuciones</Link><Link href="/profile">Perfil</Link></nav></header>
    <section className="executions-heading"><div><p className="section-kicker">Registro local</p><h1>Lo que sí hiciste.</h1><p>Registra ejercicios y series realizadas. Este historial es independiente de la rutina planificada y de Garmin.</p></div></section>
    {params.saved ? <p className="notice" role="status">Ejecución guardada en esta aplicación.</p> : null}
    {params.deleted ? <p className="notice" role="status">Registro eliminado localmente.</p> : null}
    {params.error ? <p className="notice error" role="alert">No se pudo guardar el registro. Revisa fecha, disciplina y vínculos.</p> : null}
    <section className="execution-create" aria-labelledby="execution-create-title"><div><h2 id="execution-create-title">Registrar sesión realizada</h2><p>Las series, repeticiones, carga y duración pueden quedar vacías si no las anotaste.</p></div><ExecutionForm plannedSessions={plannedSessions} activities={activities} /></section>
    <section className="execution-history" aria-labelledby="execution-history-title"><div className="execution-history-heading"><h2 id="execution-history-title">Historial manual</h2><span>{result?.executions.length ?? 0} registros</span></div>
      {!result ? <div className="empty-state"><h3>La API no responde</h3><p>Inicia el servidor local para consultar este historial.</p></div> : result.executions.length ? <ol>{result.executions.map((execution) => <li className="execution-card" key={execution.id}>
        <div className="execution-card-heading"><div><span>{sportNames[execution.sport]} · fuente manual</span><h3>{execution.title}</h3><time dateTime={execution.local_date}>{new Intl.DateTimeFormat("es-CO", { dateStyle: "long", timeZone: "UTC" }).format(new Date(`${execution.local_date}T12:00:00Z`))}</time></div><span>{execution.exercises.length} {execution.exercises.length === 1 ? "ejercicio" : "ejercicios"}</span></div>
        {execution.notes ? <p>{execution.notes}</p> : null}
        <ol className="execution-card-exercises">{[...execution.exercises].sort((a, b) => a.ordinal - b.ordinal).map((exercise) => <li key={`${exercise.ordinal}-${exercise.name}`}><strong>{exercise.name}</strong><span>{exerciseSummary(exercise, execution.sport)}{exercise.body_region ? ` · ${exercise.body_region}` : ""}</span>{execution.sport === "strength" && exercise.sets.length ? <small>{exercise.sets.map((set, index) => `#${index + 1}: ${[set.repetitions == null ? null : `${set.repetitions} rep`, set.load_kg == null ? null : `${set.load_kg} kg`].filter(Boolean).join(" · ") || "datos sin anotar"}`).join(" | ")}</small> : null}</li>)}</ol>
        {execution.planned_session_id ? <p className="execution-link-note">Vinculada manualmente a una sesión realizada.</p> : null}
        {execution.activity_external_id ? <p className="execution-link-note">Vinculada manualmente a una actividad existente.</p> : null}
        <details className="execution-edit"><summary>Corregir registro</summary><ExecutionForm execution={execution} plannedSessions={plannedSessions} activities={activities} /><form action={deleteExerciseExecution}><input type="hidden" name="execution_id" value={execution.id} /><button type="submit" className="execution-delete">Eliminar registro</button></form></details>
      </li>)}</ol> : <div className="empty-state"><h3>Aún no hay ejecuciones manuales</h3><p>Los ejercicios prescritos no se cuentan como realizados hasta que registres su ejecución.</p></div>}
    </section>
    <footer>Almacenado localmente · ninguna acción se envía a Garmin</footer>
  </main>;
}
