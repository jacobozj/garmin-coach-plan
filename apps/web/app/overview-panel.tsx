import Link from "next/link";
import type { AnalyticsMetric, AnalyticsSummary } from "./api";
import { sportName } from "./sports";

const primarySports = ["road_biking", "mountain_biking", "running", "strength_training", "stretching"];

function displayDate(value: string) {
  return new Intl.DateTimeFormat("es-CO", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" })
    .format(new Date(`${value}T12:00:00Z`));
}

function displayDuration(seconds: number | null) {
  if (seconds == null) return "—";
  const minutes = Math.round(seconds / 60);
  const hours = Math.floor(minutes / 60);
  const remaining = minutes % 60;
  return hours ? `${hours} h ${String(remaining).padStart(2, "0")} min` : `${minutes} min`;
}

function displayDistance(meters: number | null) {
  return meters == null ? "—" : `${(meters / 1000).toLocaleString("es-CO", { maximumFractionDigits: 1 })} km`;
}

function displayPace(secondsPerKm: number | null) {
  if (secondsPerKm == null || !Number.isFinite(secondsPerKm)) return "—";
  const seconds = Math.round(secondsPerKm);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")} min/km`;
}

function coverage(metric: AnalyticsMetric) {
  if (metric.eligible_count <= 0) return "Sin base elegible en el período";
  return `Cobertura ${metric.sample_count}/${metric.eligible_count} · ${metric.coverage_percent}%`;
}

function metricSource(source: string) {
  if (source.includes("synthetic")) return "Fixture de demostración";
  if (source.startsWith("derived")) return "Derivada de datos registrados";
  if (source.includes("garmin")) return "Registrada por Garmin";
  if (source === "manual_execution_log") return "Registro manual de ejecución";
  if (source.includes("manual")) return "Marcada manualmente";
  return "Fuente indicada por el perfil";
}

export function OverviewPanel({ data }: { data: AnalyticsSummary | null }) {
  const disciplines = data?.disciplines ?? {};
  const hasPlanAdherence = Object.values(disciplines).some(
    (item) => (item.plan_adherence?.eligible_sessions ?? 0) > 0,
  );
  const hasManualExecutions = Object.values(disciplines).some(
    (item) => (item.execution_session_count?.value ?? 0) > 0,
  );
  const executionDetail = (metric: AnalyticsMetric) => `${coverage(metric)} · ${metricSource(metric.source)} · ${metric.basis ?? "registro manual"}`;

  return <section className="overview-section" aria-labelledby="overview-title">
    <div className="overview-heading">
      <div><p className="section-kicker">Panorama</p><h2 id="overview-title">Tu actividad por deporte</h2></div>
      {data ? <p>{displayDate(data.start_date)}–{displayDate(data.end_date)} · {data.timezone} · {data.source === "synthetic" ? "Demostración sintética" : "Garmin"}</p> : null}
    </div>
    {!data ? <p className="overview-empty">No se pudo cargar el resumen guardado. Comprueba que la API esté activa.</p>
      : data.activity_count === 0 && !hasPlanAdherence && !hasManualExecutions ? <p className="overview-empty">Aún no hay actividades ni ejecuciones manuales en este período.</p>
      : <ul className="overview-grid">{primarySports.map((sport) => {
        const item = disciplines[sport];
        const count = item?.activity_count ?? 0;
        const distanceApplies = sport === "road_biking" || sport === "mountain_biking" || sport === "running";
        return <li className="overview-sport" key={sport}>
          <div className="overview-sport-top"><h3>{sportName(sport)}</h3><Link href={`/?sport=${encodeURIComponent(sport)}#history-title`}>Ver actividades<span className="sr-only"> de {sportName(sport)}</span></Link></div>
          <p className="overview-sport-count">{count} {count === 1 ? "actividad" : "actividades"}</p>
          {item && (count > 0 || (item.plan_adherence?.eligible_sessions ?? 0) > 0 || (item.execution_session_count?.value ?? 0) > 0) ? <>
            <dl className="overview-values">
              {count > 0 ? <div><dt>Duración registrada</dt><dd>{displayDuration(item.duration_seconds.value)}<small>{coverage(item.duration_seconds)} · {metricSource(item.duration_seconds.source)}</small></dd></div> : null}
              {distanceApplies && count > 0 ? <div><dt>Distancia registrada</dt><dd>{displayDistance(item.distance_meters.value)}<small>{coverage(item.distance_meters)} · {metricSource(item.distance_meters.source)}</small></dd></div> : null}
              {sport === "running" && item.recorded_duration_pace_seconds_per_km ? <div className="overview-derived-metric"><dt>Ritmo desde duración registrada</dt><dd>{displayPace(item.recorded_duration_pace_seconds_per_km.value)}<small>{item.recorded_duration_pace_seconds_per_km.interpretation ?? "No descuenta pausas; no equivale a ritmo en movimiento."}</small></dd></div> : null}
              {sport === "strength_training" && item.execution_session_count ? <div className="overview-derived-metric"><dt>Sesiones de fuerza registradas</dt><dd>{item.execution_session_count.value ?? 0} sesiones<small>{executionDetail(item.execution_session_count)}</small></dd></div> : null}
              {sport === "strength_training" && item.executed_set_count ? <div className="overview-derived-metric"><dt>Series registradas</dt><dd>{item.executed_set_count.value ?? 0} series<small>{executionDetail(item.executed_set_count)}</small></dd></div> : null}
              {sport === "strength_training" && item.executed_set_volume ? <div className="overview-derived-metric"><dt>Tonelaje registrado</dt><dd>{item.executed_set_volume.available ? `${item.executed_set_volume.value?.toLocaleString("es-CO", { maximumFractionDigits: 2 }) ?? "—"} kg·rep` : "Sin series con datos completos"}<small>{item.executed_set_volume.reason ?? executionDetail(item.executed_set_volume)}</small></dd></div> : null}
              {sport === "stretching" && item.execution_session_count ? <div className="overview-derived-metric"><dt>Sesiones de movilidad registradas</dt><dd>{item.execution_session_count.value ?? 0} sesiones<small>{executionDetail(item.execution_session_count)}</small></dd></div> : null}
              {sport === "stretching" && item.execution_exercise_count ? <div className="overview-derived-metric"><dt>Ejercicios de movilidad</dt><dd>{item.execution_exercise_count.value ?? 0}<small>{executionDetail(item.execution_exercise_count)}</small></dd></div> : null}
              {sport === "stretching" && item.execution_duration_seconds ? <div className="overview-derived-metric"><dt>Duración de movilidad registrada</dt><dd>{displayDuration(item.execution_duration_seconds.value)}<small>{executionDetail(item.execution_duration_seconds)}</small></dd></div> : null}
              {sport === "stretching" && item.plan_adherence ? <div className="overview-derived-metric"><dt>Adherencia del plan</dt><dd>{item.plan_adherence.percent == null ? "—" : `${item.plan_adherence.percent}%`}<small>{item.plan_adherence.completed_sessions}/{item.plan_adherence.eligible_sessions} sesiones marcadas como realizadas · {metricSource(item.plan_adherence.source)}</small></dd></div> : null}
            </dl>
          </> : <p className="overview-no-data">Sin sesiones en el período</p>}
        </li>;
      })}</ul>}
    {data && (data.activity_count > 0 || hasPlanAdherence || hasManualExecutions) ? <p className="overview-footnote">Las actividades de Garmin, las ejecuciones manuales y las sesiones planificadas son fuentes separadas. El tonelaje suma solo series con carga y repeticiones; las series incompletas reducen la cobertura. El ritmo de running se deriva de duración registrada/distancia y no descuenta pausas.</p> : null}
  </section>;
}
