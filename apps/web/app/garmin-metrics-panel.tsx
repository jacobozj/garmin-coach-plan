import type { GarminMetricDay, GarminMetricsPage, GarminMetricsSyncJob, TrainingEstimateComponent } from "./api";
import { startGarminMetricsSync } from "./actions";

const labels: Record<string, string> = {
  total_steps: "Pasos", daily_step_goal: "Meta de pasos", distance_meters: "Distancia diaria",
  floors_ascended: "Pisos subidos", floors_descended: "Pisos bajados", total_calories: "Calorías totales",
  active_calories: "Calorías activas", bmr_calories: "Calorías en reposo (Garmin)",
  highly_active_seconds: "Actividad intensa", active_seconds: "Tiempo activo", sedentary_seconds: "Tiempo sedentario",
  moderate_intensity_minutes: "Minutos moderados",
  vigorous_intensity_minutes: "Minutos vigorosos", intensity_minutes_goal: "Meta de intensidad",
  min_heart_rate_bpm: "Pulso mínimo", max_heart_rate_bpm: "Pulso máximo", resting_heart_rate_bpm: "Pulso en reposo",
  last_7_days_avg_resting_hr: "Media de pulso en reposo (7 días)", avg_stress_level: "Estrés medio (Garmin)",
  max_stress_level: "Estrés máximo (Garmin)", body_battery_charged: "Body Battery: recargado",
  body_battery_drained: "Body Battery: gastado", body_battery_highest: "Body Battery: máximo",
  body_battery_lowest: "Body Battery: mínimo", body_battery_current: "Body Battery actual",
  avg_spo2_percent: "SpO₂ media", lowest_spo2_percent: "SpO₂ mínima",
  avg_waking_respiration: "Respiración despierto", highest_respiration: "Respiración máxima",
  lowest_respiration: "Respiración mínima", score: "Preparación", level: "Nivel de preparación",
  feedback: "Comentario de Garmin", sleep_score: "Factor de sueño", recovery_time_hours: "Recuperación restante",
  acute_load: "Carga aguda", chronic_load: "Carga crónica", load_ratio: "Ratio de carga",
  acwr: "Ratio aguda/crónica", acwr_status: "Estado del ratio", tsb: "Diferencia de carga Garmin",
  training_status: "Estado de entrenamiento", training_status_feedback: "Comentario de estado",
  vo2_max: "VO₂ máx. running", cycling_vo2_max: "VO₂ máx. ciclismo",
  last_night_avg_hrv_ms: "HRV nocturna", weekly_avg_hrv_ms: "Media semanal HRV",
  last_night_5min_high_hrv_ms: "HRV máximo de 5 min", status: "Estado HRV",
  monthly_load_aerobic_low: "Carga aeróbica baja", monthly_load_aerobic_high: "Carga aeróbica alta",
  monthly_load_anaerobic: "Carga anaeróbica", training_balance_feedback: "Balance de carga",
  training_load_factor_percent: "Factor de carga", hrv_factor_percent: "Factor HRV",
  stress_history_factor_percent: "Factor de estrés", sleep_history_factor_percent: "Factor de sueño histórico",
};

const groups = [
  ["daily", "Actividad y salud diaria"], ["readiness", "Preparación y recuperación"],
  ["training", "Estado y carga de entrenamiento"], ["load_balance", "Balance de carga"],
  ["hrv", "Variabilidad cardíaca"],
] as const;

function display(value: unknown, unit: string) {
  if (typeof value === "number") return `${value.toLocaleString("es-CO", { maximumFractionDigits: 1 })} ${unit}`.trim();
  if (typeof value === "string") return value;
  if (value && typeof value === "object") {
    const balance = value as Record<string, unknown>;
    if (typeof balance.load === "number") {
      const target = typeof balance.target_min === "number" && typeof balance.target_max === "number"
        ? ` · objetivo ${balance.target_min}–${balance.target_max}` : "";
      return `${balance.load} ${unit}${target}${typeof balance.status === "string" ? ` · ${balance.status}` : ""}`;
    }
  }
  return "—";
}

function freshness(field: { source: string; carried_forward?: boolean }) {
  const source = field.source === "synthetic_fixture" ? "dato sintético" : "Garmin";
  return `${source}${field.carried_forward ? " · valor Garmin arrastrado" : ""}`;
}

function statusLabel(job: GarminMetricsSyncJob) {
  if (job.status === "succeeded") return "completada";
  if (job.status === "needs_auth") return "necesita conectar Garmin";
  if (job.status === "partial") return "interrumpida; puedes reintentar el mismo rango";
  return "en curso";
}

function estimateStatus(status: string) {
  if (status === "estimated") return "Estimación disponible";
  if (status === "needs_max_heart_rate") return "Falta configurar FC máxima";
  return "Datos insuficientes";
}

function estimateComponentValue(key: string, component: TrainingEstimateComponent) {
  if (component.score == null) return "Sin referencia suficiente";
  const current = key === "hrv" ? `${component.current.toLocaleString("es-CO", { maximumFractionDigits: 1 })} ms`
    : key === "resting_hr" ? `${component.current.toLocaleString("es-CO", { maximumFractionDigits: 1 })} bpm`
      : `${component.current.toLocaleString("es-CO", { maximumFractionDigits: 1 })}/100`;
  const baseline = component.baseline == null ? "" : ` · referencia ${component.baseline.toLocaleString("es-CO", { maximumFractionDigits: 1 })}`;
  return `${Math.round(component.score)}/100 · ${current}${baseline}`;
}

export function GarminMetricsPanel({ data, job, startDate, endDate }: {
  data: GarminMetricsPage | null; job: GarminMetricsSyncJob | null;
  startDate: string; endDate: string;
}) {
  const snapshots = data?.days.filter((day) => day.metrics) ?? [];
  const latest = snapshots.at(-1) ?? null;
  const latestMetrics = latest?.metrics;
  const labelsFor = (name: string) => labels[name] ?? name.replaceAll("_", " ");
  const countFor = (group: string, key: string) => data?.coverage[group]?.[key];

  return <section className="garmin-metrics" aria-labelledby="garmin-metrics-title">
    <div className="garmin-metrics-heading">
      <div><p className="section-kicker">Garmin · datos adicionales</p><h2 id="garmin-metrics-title">Salud y carga de entrenamiento</h2>
        <p>Datos diarios de Garmin y estimaciones propias basadas en tus registros disponibles.</p></div>
      {data ? <span>{data.days_with_data}/{data.eligible_days} días con datos · {data.timezone} · {data.mode === "synthetic" ? "Demostración sintética" : "Garmin"}</span> : null}
    </div>
    <form className="garmin-metrics-sync" action={startGarminMetricsSync}>
      <label>Desde<input type="date" name="start_date" required defaultValue={startDate} /></label>
      <label>Hasta<input type="date" name="end_date" required defaultValue={endDate} /></label>
      <button className="sync-button" type="submit">Sincronizar métricas (máx. 30 días)</button>
    </form>
    {job ? <p className="garmin-metrics-job" role="status">Sincronización {statusLabel(job)}: {job.processed_days} días procesados de {job.start_date} a {job.end_date}.</p> : null}
    {job?.last_error ? <p className="notice error" role="alert">{job.last_error}</p> : null}
    {!data ? <p className="garmin-metrics-empty">No se pudo cargar la caché de métricas. Comprueba que la API local esté activa.</p>
      : !latestMetrics ? <p className="garmin-metrics-empty">Aún no hay métricas adicionales guardadas. Elige un rango y sincroniza.</p>
      : <>
        <p className="garmin-metrics-range">Datos más recientes: <time dateTime={latest?.date}>{latest?.date}</time>. Revisa la cobertura por indicador antes de comparar períodos.</p>
        <div className="garmin-metrics-groups">{groups.map(([group, title]) => {
          const fields = latestMetrics[group as keyof typeof latestMetrics] as Record<string, { value: unknown; unit: string; source: string; carried_forward?: boolean }>;
          const entries = Object.entries(fields ?? {});
          return <section className="garmin-metric-group" key={group} aria-label={title}>
            <h3>{title}</h3>
            {entries.length ? <dl>{entries.map(([key, field]) => {
              const coverage = countFor(group, key);
              return <div key={key}><dt>{labelsFor(key)}</dt><dd>{display(field.value, field.unit)}
                <small>{freshness(field)}{coverage ? ` · cobertura ${coverage.sample_count}/${coverage.eligible_days} (${coverage.coverage_percent}%)` : ""}</small></dd></div>;
            })}</dl> : <p>Sin valores disponibles para este grupo en el período.</p>}
          </section>;
        })}</div>
        <section className="training-estimates" aria-labelledby="training-estimates-title">
          <div className="training-estimates-heading"><div><p className="section-kicker">Cálculos de la app</p><h3 id="training-estimates-title">Estimaciones locales</h3></div>
            <span>Orientativas · no son métricas Garmin</span></div>
          <div className="training-estimates-grid">
            <article className="training-estimate-card" aria-label="Señal de recuperación estimada">
              <h4>Señal de recuperación</h4>
              <strong className="training-estimate-score">{data.estimates.recovery.score == null ? "—" : `${Math.round(data.estimates.recovery.score)}/100`}</strong>
              <p>{estimateStatus(data.estimates.recovery.status)} · {data.estimates.recovery.available_signals}/{data.estimates.recovery.total_signals} señales disponibles · {data.estimates.recovery.as_of}</p>
              <dl>{Object.entries(data.estimates.recovery.components).map(([key, component]) => <div key={key}>
                <dt>{component.label}</dt><dd>{estimateComponentValue(key, component)}{component.reason ? <small>{component.reason}</small> : null}</dd>
              </div>)}</dl>
              {data.estimates.recovery.score == null ? <p className="estimate-hint">Sincroniza al menos 3–4 semanas de métricas de salud y sueño para formar referencias personales.</p> : null}
              <small>{data.estimates.recovery.method}</small>
            </article>
            <article className="training-estimate-card" aria-label="Carga cardiovascular estimada">
              <h4>Carga cardiovascular · últimos 7 días</h4>
              <strong className="training-estimate-score">{data.estimates.load.weighted_points == null ? "—" : `${data.estimates.load.weighted_points.toLocaleString("es-CO", { maximumFractionDigits: 1 })} pts`}</strong>
              <p>{estimateStatus(data.estimates.load.status)} · {data.estimates.load.activities_with_estimate ?? 0}/{data.estimates.load.eligible_activities ?? 0} actividades con pulso</p>
              {data.estimates.load.status === "needs_max_heart_rate" ? <p className="estimate-hint">Declara tu frecuencia cardíaca máxima en <a href="/profile">configuración del perfil</a> para calcular zonas.</p> : null}
              {data.estimates.load.zones?.length ? <dl>{data.estimates.load.zones.map((zone) => <div key={zone.zone}>
                <dt>Zona {zone.zone} · {zone.range_percent_max_hr} FC máx. · peso {zone.weight}</dt><dd>{zone.minutes.toLocaleString("es-CO", { maximumFractionDigits: 1 })} min</dd>
              </div>)}</dl> : null}
              <p className="estimate-hint">Series FIT: {data.estimates.load.activities_using_hr_series ?? 0}; pulso medio (aprox.): {data.estimates.load.activities_using_average_hr ?? 0}.</p>
              <small>{data.estimates.load.method ?? data.estimates.load.reason}</small>
            </article>
          </div>
        </section>
        <details className="garmin-metrics-history"><summary>Ver días del rango y datos disponibles</summary>
          <ol>{[...(data?.days ?? [])].reverse().map((day: GarminMetricDay) => <li key={day.date}>
            <time dateTime={day.date}>{day.date}</time>{day.metrics
              ? <span>{day.metrics.daily.resting_heart_rate_bpm ? `Pulso reposo ${display(day.metrics.daily.resting_heart_rate_bpm.value, "bpm")}` : "Sin pulso reposo"}
                {day.metrics.hrv.last_night_avg_hrv_ms ? ` · HRV ${display(day.metrics.hrv.last_night_avg_hrv_ms.value, "ms")}` : ""}
                {day.metrics.training.vo2_max ? ` · VO₂ ${display(day.metrics.training.vo2_max.value, "ml/kg/min")}` : ""}</span>
              : <span>Sin snapshot guardado</span>}</li>)}</ol>
        </details>
      </>}
    <p className="garmin-metrics-footnote">Las métricas originales conservan su fuente Garmin. Las estimaciones locales no replican Training Readiness, Training Load Focus ni el algoritmo Firstbeat; dependen de cobertura y configuración, no son diagnóstico ni predicción de lesión. Los espacios vacíos indican datos insuficientes, no cero.</p>
  </section>;
}
