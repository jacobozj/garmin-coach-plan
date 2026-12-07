import {
  createPlanReview, decidePlanReview, savePlanReviewSchedule,
} from "../actions";
import type { PlanReviewJob, PlanReviewSchedule } from "../api";

const weekdays = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];
const stateLabels: Record<PlanReviewJob["state"], string> = {
  queued: "En cola", running: "Preparando propuesta", pending_approval: "Pendiente de aprobación",
  accepted: "Aceptada", rejected: "Rechazada", cancelled: "Cancelada", failed: "Falló",
  stale: "Plan cambió; requiere otra revisión", needs_input: "Faltan datos", no_changes: "Sin cambios sugeridos",
};
const sportLabels: Record<string, string> = {
  road_cycling: "Ruta", mountain_biking: "MTB", running: "Running", strength: "Fuerza", mobility: "Movilidad",
};

export function PlanReviewPanel({ planId, weekStart, schedule, reviews, state, canReviewWeek }: {
  planId: string; weekStart: string; schedule: PlanReviewSchedule; reviews: PlanReviewJob[]; state?: string; canReviewWeek: boolean;
}) {
  return <section className="plan-review" aria-labelledby="plan-review-title">
    <div className="plan-review-heading"><div><p className="section-kicker">Fase 6 · revisión asistida</p><h2 id="plan-review-title">Revisión semanal</h2><p>La propuesta solo cambia el plan después de que la aceptes. Nunca publica a Garmin.</p></div>
      {canReviewWeek ? <form action={createPlanReview}><input type="hidden" name="plan_id" value={planId} /><input type="hidden" name="week_start" value={weekStart} /><button type="submit">Preparar revisión de esta semana</button></form> : <p>La semana completa debe quedar dentro del rango del plan para revisarla.</p>}
    </div>
    {state === "review_created" ? <p className="notice" role="status">Revisión preparada o ya existente para esta semana.</p> : null}
    {state === "review_accept" ? <p className="notice" role="status">Cambios aceptados y aplicados al plan local.</p> : null}
    {state === "review_reject" ? <p className="notice" role="status">Propuesta rechazada. El plan no cambió.</p> : null}
    {state === "review_cancel" ? <p className="notice" role="status">Revisión cancelada.</p> : null}
    {state === "schedule_saved" ? <p className="notice" role="status">Horario de revisión guardado.</p> : null}
    {state === "review_error" ? <p className="notice error" role="alert">No se pudo completar la acción. El plan puede haber cambiado; vuelve a cargar y revisa el estado.</p> : null}
    <details className="plan-review-schedule"><summary>Programación semanal opcional</summary>
      <form action={savePlanReviewSchedule}>
        <input type="hidden" name="plan_id" value={planId} /><input type="hidden" name="week_start" value={weekStart} />
        <label className="plan-review-check"><input type="checkbox" name="enabled" defaultChecked={schedule.enabled} /> Activar propuesta semanal automática</label>
        <label className="plan-review-check"><input type="checkbox" name="paused" defaultChecked={schedule.paused} /> Pausar temporalmente</label>
        <div className="plan-form-pair"><label>Día<select name="weekday" defaultValue={schedule.weekday}>{weekdays.map((day, index) => <option value={index} key={day}>{day}</option>)}</select></label>
          <label>Hora local<input name="local_time" type="time" required defaultValue={schedule.local_time.slice(0, 5)} /></label></div>
        <label>Zona horaria IANA<input name="timezone" required maxLength={100} defaultValue={schedule.timezone} /></label>
        <p>Configurado para {weekdays[schedule.weekday]} a las {schedule.local_time.slice(0, 5)} · {schedule.timezone}. Debe estar ejecutándose la API local para iniciar el job.</p>
        <button type="submit">Guardar horario</button>
      </form>
    </details>
    <div className="plan-review-list"><h3>Propuestas recientes</h3>
      {reviews.length === 0 ? <p>No hay revisiones. Puedes preparar una ahora o activar un horario.</p> : reviews.map((review) => <article className="plan-review-item" key={review.id}>
        <header><strong>Semana del {review.week_start}</strong><span>{stateLabels[review.state]}</span></header>
        <p>Revisión base {review.baseline_revision}{review.proposal ? ` · ${review.proposal.summary.adds} altas · ${review.proposal.summary.updates} cambios` : ""}</p>
        {review.proposal?.plan_engine?.reasons?.map((reason: { code: string; message: string }) => <p className="plan-review-reason" key={reason.code}>{reason.message}</p>)}
        {review.proposal?.changes.map((change, index) => <div className="plan-review-change" key={`${change.date}-${index}`}>
          <strong>{change.action === "add" ? "Añadir" : change.action === "update" ? "Cambiar" : "Conservar"} · {change.date}</strong>
          {change.current ? <span>Actual: {sportLabels[change.current.sport ?? ""] ?? change.current.sport ?? "Descanso"}{change.current.duration_minutes ? ` · ${change.current.duration_minutes} min` : ""}</span> : null}
          {change.proposed ? <span>Propuesta: {sportLabels[change.proposed.sport] ?? change.proposed.sport} · {change.proposed.duration_minutes} min</span> : null}
          {change.workout_change ? <span>Workout: {change.workout_change.before ? "vinculado" : "ninguno"} → {change.workout_change.after ? "se conserva" : "ninguno"}</span> : null}
          <p>{change.reason}</p>
          {change.evidence ? <small>Evidencia: {change.evidence.recent_samples ?? 0} sesiones; mediana {change.evidence.observed_median_minutes ?? "—"} min; promedio semanal {change.evidence.recent_weekly_minutes ?? "—"} min.</small> : null}
        </div>)}
        {review.state === "pending_approval" ? <div className="plan-review-decisions">
          <form action={decidePlanReview}><input type="hidden" name="plan_id" value={planId} /><input type="hidden" name="job_id" value={review.id} /><input type="hidden" name="week_start" value={weekStart} /><input type="hidden" name="decision" value="accept" /><button type="submit">Aceptar cambios</button></form>
          <form action={decidePlanReview}><input type="hidden" name="plan_id" value={planId} /><input type="hidden" name="job_id" value={review.id} /><input type="hidden" name="week_start" value={weekStart} /><input type="hidden" name="decision" value="reject" /><button className="secondary" type="submit">Rechazar</button></form>
        </div> : null}
        {review.state === "queued" || review.state === "running" ? <form action={decidePlanReview}><input type="hidden" name="plan_id" value={planId} /><input type="hidden" name="job_id" value={review.id} /><input type="hidden" name="week_start" value={weekStart} /><input type="hidden" name="decision" value="cancel" /><button className="secondary" type="submit">Cancelar revisión</button></form> : null}
      </article>)}
    </div>
  </section>;
}
