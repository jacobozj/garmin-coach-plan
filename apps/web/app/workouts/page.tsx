import Link from "next/link";
import { createWorkoutFromTemplate, deleteWorkout, retryWorkoutPublication, publishWorkout } from "../actions";
import { apiFetch } from "../api";
import { WorkoutEditor, type Step } from "./workout-editor";

export const dynamic = "force-dynamic";

type Workout = { id: string; name: string; sport: string; steps: Step[]; revision: number; updated_at: string };
type Preview = { revision: number; preview_hash: string | null; valid: boolean; issues: { path: string; message: string }[]; flags: { code: string; path: string; message: string }[]; known_duration_seconds: number; duration_complete: boolean; garmin_translation: string; garmin_dto_preview: Record<string, unknown> | null; external_effect: boolean };
type Publication = { id: string; workout_id: string; state: string; attempts: number; last_error_code: string | null; external_effect: boolean; steps: { upload: { status: string; workout_id: string | null }; schedule: { status: string; scheduled_workout_id: string | null; calendar_date: string | null }; device: { status: string; request_id: string | null; device_id: string | null; delivery_confirmed: boolean } } };
type PublicationMode = { mode: "simulation" | "garmin" | "unavailable"; external_effect: boolean; supports_device_delivery: boolean; available: boolean };
const sports = [["road_cycling", "Ciclismo de ruta"], ["mountain_biking", "MTB"], ["running", "Running"], ["strength", "Fuerza"], ["mobility", "Movilidad"]];
const starter: Step[] = [{ kind: "warmup", duration_type: "seconds", duration_value: null, target: null, notes: "" }];
const formatDuration = (seconds: number) => `${Math.floor(seconds / 3600)} h ${String(Math.floor(seconds % 3600 / 60)).padStart(2, "0")} min`;
function flattenSteps(steps: Step[], prefix = ""): { key: string; label: string; detail: string; depth: number }[] {
  return steps.flatMap((step, index) => {
    const key = prefix ? `${prefix}.${index + 1}` : String(index + 1);
    const detail = step.duration_type === "seconds" ? `${Math.round(step.duration_value ?? 0)} s`
      : step.duration_type === "meters" ? `${step.duration_value} m · tiempo sin estimar`
        : step.duration_type === "repetitions" ? `${step.duration_value} repeticiones · tiempo sin estimar`
        : step.kind === "open" ? "Paso abierto" : step.kind === "repeat" ? `${step.repeat_count} repeticiones` : "Sin duración";
    const own = [{ key, label: step.kind === "repeat" ? `Bloque ${key}` : step.kind, detail, depth: key.split(".").length - 1 }];
    return step.kind === "repeat" ? [...own, ...flattenSteps(step.steps ?? [], key)] : own;
  });
}

export default async function WorkoutsPage({ searchParams }: { searchParams: Promise<{ workout?: string; saved?: string; created?: string; deleted?: string; error?: string; operation?: string }> }) {
  const params = await searchParams;
  const listResult = await apiFetch<{ workouts: Workout[] }>("/api/workouts").then((value) => value, () => null);
  const publicationMode = await apiFetch<PublicationMode>("/api/publication-mode").then((value) => value, () => ({ mode: "unavailable" as const, external_effect: false, supports_device_delivery: false, available: false }));
  const workouts = listResult?.workouts ?? [];
  let selected = workouts.find((item) => item.id === params.workout) ?? null;
  if (params.workout && !selected) selected = await apiFetch<{ workout: Workout }>(`/api/workouts/${encodeURIComponent(params.workout)}`).then((value) => value.workout, () => null);
  const preview = selected ? await apiFetch<Preview>(`/api/workouts/${encodeURIComponent(selected.id)}/preview`).then((value) => value, () => null) : null;
  const operation = params.operation ? await apiFetch<Publication>(`/api/publications/${encodeURIComponent(params.operation)}`).then((value) => value, () => null) : null;
  const steps = selected?.steps ?? starter;

  return <main className="shell workout-shell" id="main-content">
    <header className="topbar"><Link className="brand-name" href="/">Garmin Coach</Link><nav className="topbar-nav" aria-label="Navegación principal"><Link href="/plan">Plan</Link><Link href="/executions">Ejecuciones</Link><Link href="/profile">Perfil</Link><span className="topbar-tag">Editor local</span></nav></header>
    <section className="workout-heading"><div><p className="section-kicker">Entrenamientos estructurados</p><h1>Diseña cada bloque.</h1><p>Define pasos, repeticiones y objetivos. Revisa el DTO antes de confirmar la publicación.</p></div><a className="workout-new" href="/workouts">＋ Nuevo workout</a></section>
    {params.saved ? <p className="notice" role="status">Workout guardado. La revisión local quedó actualizada.</p> : null}
    {params.created ? <p className="notice" role="status">Plantilla copiada a tu biblioteca. Revisa y edita el preview.</p> : null}
    {params.deleted ? <p className="notice" role="status">Workout eliminado junto con sus revisiones.</p> : null}
    {params.error && !["publish", "retry", "confirm"].includes(params.error) ? <p className="notice workout-error" role="alert">No se pudo guardar, copiar la plantilla o eliminar. Revisa los pasos y vuelve a intentar.</p> : null}
    {params.error === "publish" || params.error === "retry" ? <p className="notice workout-error" role="alert">No se pudo completar la publicación. Revisa el estado y confirma que el preview siga vigente antes de reintentar.</p> : null}
    {params.error === "confirm" ? <p className="notice workout-error" role="alert">Marca la casilla de confirmación antes de publicar.</p> : null}
    {!listResult ? <section className="workout-panel"><h2>API local no disponible</h2><p>Inicia la API para cargar y guardar workouts locales.</p></section> : <>
      <section className="workout-panel workout-template-panel"><div className="workout-panel-heading"><div><p className="section-kicker">Punto de partida</p><h2>Crear desde plantilla</h2></div><span className="workout-source">Copia local</span></div><p className="workout-hint">Elige una estructura inicial para tu disciplina. Se crea una copia editable; la plantilla no cambia.</p><form action={createWorkoutFromTemplate} className="workout-template-form"><label>Plantilla<select name="template_id" required defaultValue=""><option value="" disabled>Selecciona una disciplina</option><option value="road_endurance">Fondo de ruta</option><option value="mountain_endurance">Fondo MTB</option><option value="running_intervals">Intervalos de running</option><option value="strength_basics">Fuerza · sentadillas</option><option value="mobility_flow">Movilidad general</option></select></label><button type="submit">Crear copia y revisar</button></form></section>
      <div className="workout-layout">
      <aside className="workout-list"><h2>Biblioteca <span>{workouts.length}</span></h2>{workouts.length ? workouts.map((item) => <Link key={item.id} className={`workout-list-item${item.id === selected?.id ? " selected" : ""}`} href={`/workouts?workout=${encodeURIComponent(item.id)}`}><strong>{item.name}</strong><span>{sports.find(([key]) => key === item.sport)?.[1] ?? item.sport} · revisión {item.revision}</span></Link>) : <p>Aún no hay workouts guardados.</p>}</aside>
      <div className="workout-main">
        <section className="workout-panel"><div className="workout-panel-heading"><div><p className="section-kicker">{selected ? `Revisión ${selected.revision}` : "Borrador nuevo"}</p><h2>{selected ? "Editar workout" : "Crear workout"}</h2></div>{selected ? <span className="workout-source">Solo local</span> : null}</div>
          <WorkoutEditor workoutId={selected?.id ?? ""} initialName={selected?.name ?? ""} initialSport={(selected?.sport ?? "running") as "road_cycling" | "mountain_biking" | "running" | "strength" | "mobility"} initialSteps={steps as Step[]} />
          {selected ? <form action={deleteWorkout} className="workout-delete-form"><input type="hidden" name="workout_id" value={selected.id} /><button className="workout-delete" type="submit">Eliminar workout</button></form> : null}
        </section>
        <section className="workout-panel workout-preview" aria-labelledby="preview-title"><div className="workout-panel-heading"><div><p className="section-kicker">Revisión local {preview ? `· #${preview.revision}` : ""}</p><h2 id="preview-title">Vista previa</h2></div><span className="preview-status">{preview ? preview.valid ? "Estructura válida" : "Requiere datos" : "Guarda para previsualizar"}</span></div>
          {preview ? <><div className="preview-metrics"><div><span>Tiempo conocido</span><strong>{formatDuration(preview.known_duration_seconds)}</strong></div><div><span>Estimación</span><strong>{preview.duration_complete ? "Completa" : "Parcial"}</strong></div><div><span>Efecto externo</span><strong>{publicationMode.external_effect ? "Publicación Garmin al confirmar" : "Ninguno"}</strong></div></div>
            <ul className="preview-steps">{flattenSteps(steps).map((step) => <li key={step.key} style={{ marginLeft: `${step.depth * 16}px` }}><span>{step.key}</span><div><strong>{step.label}</strong><small>{step.detail}</small></div></li>)}</ul>
            {[...preview.issues, ...preview.flags].map((issue, index) => <p className="preview-issue" key={`${issue.path}-${index}`}><strong>{issue.path}</strong> · {issue.message}</p>)}
            <p className="preview-footnote">{preview.garmin_translation === "preview_ready" ? "DTO Garmin construido localmente para el subconjunto auditado." : "La traducción está bloqueada por incompatibilidades o datos faltantes."} {!publicationMode.available ? "No se pudo verificar el modo de publicación; publicar no está disponible." : publicationMode.external_effect ? "La operación requiere tu confirmación explícita y enviará el workout a Garmin Connect." : "El modo simulación no envía datos a Garmin."}</p>
            {preview.garmin_dto_preview ? <details className="garmin-dto"><summary>Inspeccionar DTO de vista previa</summary><pre>{JSON.stringify(preview.garmin_dto_preview, null, 2)}</pre></details> : null}
            {selected && preview.valid && preview.preview_hash && preview.garmin_dto_preview && publicationMode.available ? <form action={publishWorkout} className="publication-confirm-form">
              <input type="hidden" name="workout_id" value={selected.id} /><input type="hidden" name="revision" value={selected.revision} /><input type="hidden" name="preview_hash" value={preview.preview_hash} />
              <h3>{publicationMode.external_effect ? "Publicar en Garmin" : "Simular publicación"}</h3><p>{publicationMode.external_effect ? "Revisa el workout y la fecha. Al confirmar, se creará en Garmin Connect y se agendará si elegiste una fecha." : "Revisa la fecha y el destino. Esto crea IDs sintéticos locales; no contacta Garmin."}</p>
              <label>Fecha de agenda <span>opcional</span><input name="calendar_date" type="date" /></label>
              {publicationMode.supports_device_delivery ? <label>Dispositivo de prueba <span>opcional</span><select name="device_id" defaultValue=""><option value="">No enviar a dispositivo</option><option value="synthetic-watch-1">Dispositivo sintético 1</option><option value="synthetic-watch-2">Dispositivo sintético 2</option></select></label> : <p className="preview-footnote">El envío directo al reloj queda desactivado; la agenda llega al calendario del dispositivo en su próxima sincronización.</p>}
              <label className="publication-consent"><input type="checkbox" name="confirm" value="yes" required />{publicationMode.external_effect ? "Confirmo crear este workout en Garmin Connect y agendarlo con los datos seleccionados." : "Confirmo esta simulación con los datos seleccionados arriba."}</label>
              <button type="submit">{publicationMode.external_effect ? "Confirmar publicación en Garmin" : "Confirmar simulación local"}</button>
            </form> : null}
          </> : <p className="workout-empty-preview">Guarda el workout para revisar su duración, objetivos sin base y pasos abiertos.</p>}
        </section>
        {operation ? <section className="workout-panel workout-operation" aria-labelledby="operation-title"><div className="workout-panel-heading"><div><p className="section-kicker">{operation.external_effect ? "Publicación Garmin" : "Simulación"} · {operation.id.slice(0, 8)}</p><h2 id="operation-title">Estado: {operation.state}</h2></div><span className="workout-source">{operation.external_effect ? "Efecto externo" : "Sin efecto externo"}</span></div>
          <div className="operation-steps">{Object.entries(operation.steps).map(([name, step]) => <div key={name}><span>{name === "upload" ? "Crear workout" : name === "schedule" ? "Agendar" : "Dispositivo"}</span><strong>{step.status}</strong>{"workout_id" in step && step.workout_id ? <code>ID {step.workout_id}</code> : null}{"scheduled_workout_id" in step && step.scheduled_workout_id ? <code>ID {step.scheduled_workout_id} · {step.calendar_date}</code> : null}{"request_id" in step && step.request_id ? <code>Solicitud {step.request_id}</code> : null}</div>)}</div>
          {operation.steps.device.status === "requested" ? <p className="preview-footnote">La solicitud del simulador fue aceptada; no representa recepción en un dispositivo físico.</p> : null}
          {operation.last_error_code ? <p className="preview-issue">Estado recuperable: {operation.last_error_code}.</p> : null}
          {operation.state === "failed" || operation.state === "unknown" || operation.state === "pending_upload" ? <form action={retryWorkoutPublication}><input type="hidden" name="workout_id" value={operation.workout_id} /><input type="hidden" name="operation_id" value={operation.id} /><button className="publication-retry" type="submit">Revisar estado y reintentar operación pendiente</button></form> : null}
        </section> : null}
      </div>
      </div>
    </>}
    <footer className="workout-footer">Workouts locales · separados del calendario, las actividades realizadas y las publicaciones Garmin.</footer>
  </main>;
}
