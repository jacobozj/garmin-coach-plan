import Link from "next/link";
import { apiFetch } from "../api";
import { createReportSnapshot } from "../actions";

export const dynamic = "force-dynamic";

type Search = { period_type?: string; reference_date?: string; start_date?: string; end_date?: string; sport?: string; saved?: string; error?: string };
type Report = {
  schema_version: number; calculation_version: string; generated_at: string;
  period: { type: string; from: string; to: string; timezone: string };
  source: { activity: string; watermarks: Record<string, string | null> };
  sections: {
    activities: { disciplines: Record<string, Record<string, number | { value: number | null; unit: string; sample_count: number; eligible_count: number; coverage_percent: number; source: string; basis?: string; available?: boolean; reason?: string }>> };
    recovery: { metrics: { metric: string; value: number | null; unit: string; numerator: number; denominator: number; coverage: number; source: string; basis: string }[] };
    garmin_metrics: { metrics: { metric: string; value: number | string | null; unit: string; numerator: number; denominator: number; coverage: number; source: string; basis: string }[]; eligible_days: number; days_with_data: number };
    comparison: { available: boolean; disciplines: Record<string, { available: boolean; reason?: string; eligible_activity_count: number; aggregation?: string; metrics: { key: string; label: string; value: number | null; unit: string; numerator: number; denominator: number; coverage_percent: number; source: string; basis: string }[] }> };
    power_duration: { available: boolean; disciplines: Record<string, { available: boolean; eligible_activity_count: number; unit: string; source: string; method: string; aggregation: string; points: { duration_seconds: number; max_average_watts: number | null; contributing_activity_count: number; eligible_activity_count: number; coverage_percent: number; unit: string; source: string; selected_field_sources: string[]; basis: string }[] }> };
  };
};
type Snapshots = { snapshots: { id: string; period_type: string; start_date: string; end_date: string; timezone: string; generated_at: string; calculation_version: string }[] };

const sports: Record<string, string> = { road_biking: "Ruta", mountain_biking: "MTB", running: "Running", strength_training: "Fuerza", stretching: "Estiramientos" };
const labels: Record<string, string> = { activity_count: "Actividades de Garmin", duration_seconds: "Duración de actividades", distance_meters: "Distancia de actividades", recorded_duration_pace_seconds_per_km: "Ritmo derivado de duración registrada", execution_session_count: "Sesiones manuales", executed_set_count: "Series ejecutadas", executed_set_volume: "Tonelaje ejecutado", execution_exercise_count: "Ejercicios de movilidad", execution_duration_seconds: "Duración de movilidad", plan_adherence: "Adherencia al plan" };

function metricParts(value: Report["sections"]["activities"]["disciplines"][string][string]) {
  if (typeof value === "number") return { value, unit: "actividades", coverage: 100, sample: value, eligible: value, source: "resumen de actividades en caché", basis: "conteo de actividades", unavailable: false, reason: "" };
  const obj = value as Exclude<typeof value, number>;
  return { value: obj.value, unit: obj.unit, coverage: obj.coverage_percent, sample: obj.sample_count, eligible: obj.eligible_count, source: obj.source, basis: obj.basis ?? "valores registrados", unavailable: obj.available === false, reason: obj.reason ?? "" };
}

export default async function ReportsPage({ searchParams }: { searchParams: Promise<Search> }) {
  const params = await searchParams;
  const periodType = params.period_type === "month" || params.period_type === "custom" ? params.period_type : "week";
  const effectiveZone = process.env.APP_TIMEZONE ?? "America/Bogota";
  const localDate = new Intl.DateTimeFormat("en-CA", { timeZone: effectiveZone, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date());
  const today = `${localDate.find(part => part.type === "year")?.value}-${localDate.find(part => part.type === "month")?.value}-${localDate.find(part => part.type === "day")?.value}`;
  const referenceDate = params.reference_date ?? today;
  const startDate = params.start_date ?? today;
  const endDate = params.end_date ?? today;
  const query = new URLSearchParams({ period_type: periodType });
  if (periodType === "custom") { query.set("start_date", startDate); query.set("end_date", endDate); }
  else query.set("reference_date", referenceDate);
  const [previewResult, snapshotsResult] = await Promise.allSettled([
    apiFetch<Report>(`/api/reports/preview?${query}`), apiFetch<Snapshots>("/api/reports/snapshots"),
  ]);
  const report = previewResult.status === "fulfilled" ? previewResult.value : null;
  const snapshots = snapshotsResult.status === "fulfilled" ? snapshotsResult.value.snapshots : [];
  const selectedSport = params.sport ?? "all";
  const disciplines = report ? Object.entries(report.sections.activities.disciplines).filter(([key]) => selectedSport === "all" || selectedSport === key) : [];

  return <main className="shell" id="main-content">
    <header className="topbar"><Link className="brand-name" href="/">Garmin Coach</Link><nav className="topbar-nav" aria-label="Navegación principal"><Link href="/plan">Plan</Link><Link href="/workouts">Workouts</Link><Link href="/reports" aria-current="page">Reportes</Link><Link href="/profile">Perfil</Link></nav></header>
    <section className="hero"><div className="hero-copy"><p className="section-kicker">Análisis trazable</p><h1 id="page-title">Reportes</h1><p>Consulta una semana, un mes o un rango local. Los snapshots guardan una copia reproducible de los datos disponibles.</p></div></section>
    {params.saved ? <p role="status">Snapshot guardado.</p> : null}{params.error ? <p role="alert">No se pudo guardar el snapshot.</p> : null}
    <section className="overview-section" aria-labelledby="period-title"><div className="overview-heading"><h2 id="period-title">Periodo del informe</h2><p>Zona de cálculo: {report?.period.timezone ?? "America/Bogota"}</p></div>
      <form className="report-controls" method="get">
        <label>Periodo<select name="period_type" defaultValue={periodType}><option value="week">Semana ISO</option><option value="month">Mes calendario</option><option value="custom">Rango personalizado</option></select></label>
        {periodType === "custom" ? <><label>Desde<input type="date" name="start_date" defaultValue={startDate} required /></label><label>Hasta<input type="date" name="end_date" defaultValue={endDate} required /></label></> : <label>Fecha de referencia<input type="date" name="reference_date" defaultValue={referenceDate} required /></label>}
        <label>Disciplina<select name="sport" defaultValue={selectedSport}><option value="all">Todas</option>{Object.entries(sports).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></label>
        <button type="submit">Ver informe</button>
      </form>
      {report ? <><p className="report-period">{report.period.from} — {report.period.to} · {report.period.timezone} · cálculo {report.calculation_version}</p>
        <form action={createReportSnapshot}><input type="hidden" name="period_type" value={periodType} />{periodType === "custom" ? <><input type="hidden" name="start_date" value={startDate} /><input type="hidden" name="end_date" value={endDate} /></> : <input type="hidden" name="reference_date" value={referenceDate} />}<button type="submit">Guardar snapshot inmutable</button></form>
        <div className="report-grid">{disciplines.map(([sport, values]) => <article className="overview-sport" key={sport}><h3>{sports[sport] ?? sport}</h3><dl className="report-metrics">{Object.entries(values).map(([key, value]) => { const metric = metricParts(value); return <div key={key}><dt>{labels[key] ?? key}</dt><dd>{metric.unavailable || metric.value == null ? "Sin datos" : `${metric.value} ${metric.unit}`}</dd><small>{metric.unavailable ? metric.reason : `Cobertura ${metric.coverage}% (${metric.sample}/${metric.eligible}) · ${metric.source} · ${metric.basis}`}</small></div>; })}</dl></article>)}</div>
        <section className="report-recovery"><h2>Recuperación</h2><div className="report-grid">{report.sections.recovery.metrics.map(metric => <article className="overview-sport" key={metric.metric}><h3>{metric.metric}</h3><p>{metric.value == null ? "Sin datos" : `${metric.value} ${metric.unit}`}</p><small>Cobertura {metric.coverage}% ({metric.numerator}/{metric.denominator} días) · {metric.source} · {metric.basis}</small></article>)}</div></section>
        <section className="report-recovery"><h2>Métricas Garmin de salud y entrenamiento</h2><p className="report-pending">Promedios diarios cuando el valor es numérico; para estados se muestra el último valor disponible. Los días sin medición no cuentan como cero.</p><div className="report-grid">{report.sections.garmin_metrics.metrics.map(metric => <article className="overview-sport" key={metric.metric}><h3>{metric.metric.replaceAll("_", " ")}</h3><p>{metric.value == null ? "Sin datos" : `${metric.value} ${metric.unit}`}</p><small>Cobertura {metric.coverage}% ({metric.numerator}/{metric.denominator} días) · {metric.source} · {metric.basis}</small></article>)}</div>{report.sections.garmin_metrics.metrics.length === 0 ? <p>Sin snapshots de estas métricas para el periodo. Puedes sincronizarlas desde el inicio.</p> : null}</section>
        <section className="report-recovery"><h2>Comparación por actividad</h2><p className="report-pending">Mediana por actividad, con solapamiento interno deduplicado. Las métricas ausentes no se estiman.</p><div className="report-grid">{Object.entries(report.sections.comparison.disciplines).filter(([key]) => selectedSport === "all" || selectedSport === key).map(([sport, summary]) => <article className="overview-sport" key={sport}><h3>{sports[sport] ?? sport}</h3>{summary.available ? <><p>{summary.aggregation} · {summary.eligible_activity_count} actividades elegibles</p><dl className="report-metrics">{summary.metrics.map(metric => <div key={metric.key}><dt>{metric.label}</dt><dd>{metric.value == null ? "Sin datos" : `${metric.value} ${metric.unit}`}</dd><small>Cobertura {metric.coverage_percent}% ({metric.numerator}/{metric.denominator}) · {metric.source} · {metric.basis}</small></div>)}</dl></> : <p>Sin comparación: {summary.reason} ({summary.eligible_activity_count} elegibles).</p>}</article>)}</div></section>
        <section className="report-recovery"><h2>Curva de potencia del periodo</h2><p className="report-pending">Máximo entre los mejores promedios por actividad; no se promedian curvas. Cobertura calculada sobre actividades de ciclismo elegibles.</p><div className="report-grid">{Object.entries(report.sections.power_duration.disciplines).filter(([key]) => selectedSport === "all" || selectedSport === key).map(([sport, curve]) => <article className="overview-sport" key={sport}><h3>{sports[sport] ?? sport}</h3><p>{curve.method}</p><dl className="report-metrics">{curve.points.map(point => <div key={point.duration_seconds}><dt>Máximo promedio · {point.duration_seconds} s</dt><dd>{point.max_average_watts == null ? "Sin muestras" : `${point.max_average_watts} ${point.unit}`}</dd><small>Cobertura {point.coverage_percent}% ({point.contributing_activity_count}/{point.eligible_activity_count}) · {point.source}{point.selected_field_sources.length ? ` · campos ${point.selected_field_sources.join(", ")}` : ""} · {point.basis}</small></div>)}</dl></article>)}</div></section>
      </> : <p role="alert">No se pudo cargar el preview. Revisa las fechas e inténtalo de nuevo.</p>}
    </section>
    <section className="overview-section"><div className="overview-heading"><h2>Snapshots guardados</h2><p>JSON conserva el contenido; CSV entrega filas planas con cobertura y fuente.</p></div>{snapshots.length ? <ul className="report-snapshot-list">{snapshots.map(snapshot => <li key={snapshot.id}><span><strong>{snapshot.period_type}</strong> · {snapshot.start_date} — {snapshot.end_date} · {snapshot.timezone}</span><span><a href={`/api/reports/snapshots/${encodeURIComponent(snapshot.id)}/export?format=json`}>JSON</a><a href={`/api/reports/snapshots/${encodeURIComponent(snapshot.id)}/export?format=csv`}>CSV</a></span></li>)}</ul> : <p>No hay snapshots guardados.</p>}</section>
  </main>;
}
