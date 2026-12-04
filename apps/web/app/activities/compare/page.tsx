import Link from "next/link";
import { apiFetch, type ActivityPage } from "../../api";
import { sportName } from "../../sports";

export const dynamic = "force-dynamic";

type CompareParams = { activity_ids?: string | string[]; from_date?: string; to_date?: string };
type Comparison = {
  mode: "demo" | "real";
  source: "synthetic_fixture" | "garmin_activity_cache";
  sport_group: string;
  window: { start_date: string | null; end_date: string | null; activity_count: number };
  duration_comparison: { minimum_seconds: number | null; maximum_seconds: number | null; spread_seconds: number | null; normalized: false };
  activities: { id: string; name: string; sport: string | null; local_date: string | null; duration_seconds: number | null; distance_meters: number | null }[];
  metrics: { key: string; label: string; unit: string; available_count: number; eligible_count: number; coverage_percent: number; values: { activity_id: string; value: number | null; source: string | null; missing_reason: string | null }[] }[];
  warnings: string[];
};

function formatValue(value: number | null, unit: string): string {
  if (value == null) return "Sin datos";
  const digits = unit === "s" ? 0 : unit === "m" ? 0 : 1;
  const formatted = value.toLocaleString("es-CO", { maximumFractionDigits: digits });
  return unit === "s" ? `${Math.floor(value / 60)} min` : [formatted, unit].filter(Boolean).join(" ");
}

export default async function CompareActivitiesPage({ searchParams }: { searchParams: Promise<CompareParams> }) {
  const params = await searchParams;
  const ids = params.activity_ids == null ? [] : Array.isArray(params.activity_ids) ? params.activity_ids : [params.activity_ids];
  const selected = new Set(ids);
  const invalidRange = Boolean(params.from_date && params.to_date && params.from_date > params.to_date);
  const query = new URLSearchParams({ offset: "0", limit: "100" });
  if (params.from_date) query.set("from_date", params.from_date);
  if (params.to_date) query.set("to_date", params.to_date);

  const list = invalidRange ? null : await apiFetch<ActivityPage>(`/api/activities?${query}`).catch(() => null);
  let comparison: Comparison | null = null;
  let comparisonError = "";
  if (ids.length) {
    try {
      comparison = await apiFetch<Comparison>("/api/analytics/compare", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ activity_ids: ids }),
      });
    } catch {
      comparisonError = "No se pudieron comparar. Elige de 2 a 4 actividades compatibles del mismo deporte que estén guardadas en la caché local.";
    }
  }
  const valuesByMetric = comparison?.metrics.map((metric) => ({
    ...metric,
    valuesById: new Map(metric.values.map((value) => [value.activity_id, value])),
  })) ?? [];

  return <main className="shell compare-shell" id="main-content">
    <header className="topbar"><Link className="brand-name" href="/">Garmin Coach</Link><nav className="topbar-nav" aria-label="Navegación principal"><Link href="/">Historial</Link><Link href="/plan">Plan</Link><Link href="/workouts">Workouts</Link></nav></header>
    <Link className="back-link" href="/#history-title">← Volver al historial</Link>
    <section className="compare-heading"><div><p className="section-kicker">Análisis de actividades</p><h1>Compara sesiones.</h1><p>Elige actividades del mismo deporte para contrastar solo los campos registrados y disponibles.</p></div><span>{list?.mode === "demo" ? "Datos sintéticos" : list ? "Caché Garmin" : "API sin conexión"}</span></section>
    {invalidRange ? <p className="compare-alert" role="alert">La fecha inicial no puede ser posterior a la fecha final.</p> : null}
    {!list && !invalidRange ? <section className="compare-panel"><h2>API local no disponible</h2><p>Inicia la API para cargar las actividades guardadas.</p></section> : null}
    {list ? <form action="/activities/compare" method="get" className="compare-picker">
      <div className="compare-panel-heading"><div><p className="section-kicker">Selección</p><h2>Elige de 2 a 4 actividades</h2></div><span>Máximo 100 por consulta</span></div>
      <p>Las comparaciones exigen deportes compatibles. Los campos sin datos se muestran como ausentes; no se consultará Garmin desde esta página.</p>
      <div className="compare-filters">
        <label>Desde<input type="date" name="from_date" defaultValue={params.from_date ?? ""} /></label>
        <label>Hasta<input type="date" name="to_date" defaultValue={params.to_date ?? ""} /></label>
        <button type="submit">Filtrar actividades</button>
      </div>
      <fieldset className="compare-activity-list"><legend>Actividades disponibles ({list.total})</legend>
        {list.activities.length ? list.activities.map((activity) => <label key={activity.id} className="compare-activity-option">
          <input type="checkbox" name="activity_ids" value={activity.id} defaultChecked={selected.has(activity.id)} />
          <span className="sport-pill">{sportName(activity.type)}</span>
          <span className="compare-activity-copy"><strong>{activity.name}</strong><small>{activity.local_date ?? "Fecha no disponible"}</small></span>
          <span className="compare-activity-meta">{formatValue(activity.distance_meters == null ? null : activity.distance_meters / 1000, "km")} · {formatValue(activity.duration_seconds, "s")}</span>
        </label>) : <p>No hay actividades en ese rango.</p>}
      </fieldset>
      <button type="submit" className="compare-submit">Comparar seleccionadas</button>
    </form> : null}

    {comparisonError ? <p className="compare-alert" role="alert">{comparisonError}</p> : null}
    {comparison ? <section className="compare-results" aria-labelledby="compare-results-title">
      <div className="compare-panel-heading"><div><p className="section-kicker">{comparison.source === "synthetic_fixture" ? "Datos sintéticos" : "Caché local de Garmin"} · {comparison.sport_group}</p><h2 id="compare-results-title">Resultados</h2></div><span>{comparison.activities.length} actividades</span></div>
      <p className="compare-window">Ventana: {comparison.window.start_date ?? "sin fecha"} — {comparison.window.end_date ?? "sin fecha"}. Duración no normalizada; diferencia entre sesiones: {formatValue(comparison.duration_comparison.spread_seconds, "s")}.</p>
      {comparison.warnings.map((warning) => <p className="compare-warning" key={warning}>{warning}</p>)}
      <div className="compare-table-wrap"><table className="compare-table"><thead><tr><th scope="col">Campo · cobertura</th>{comparison.activities.map((activity) => <th scope="col" key={activity.id}><span>{activity.name}</span><small>{activity.local_date ?? "Fecha no disponible"}</small></th>)}</tr></thead><tbody>{valuesByMetric.map((metric) => <tr key={metric.key}>
        <th scope="row"><strong>{metric.label}</strong><small>{metric.available_count}/{metric.eligible_count} · {metric.coverage_percent}%</small></th>
        {comparison.activities.map((activity) => { const value = metric.valuesById.get(activity.id); return <td key={activity.id}>{formatValue(value?.value ?? null, metric.unit)}{value?.source ? <small>{value.source === "activity_detail" ? "Detalle" : "Resumen"}</small> : null}</td>; })}
      </tr>)}</tbody></table></div>
      <p className="compare-footnote">Frecuencia cardiaca y potencia solo aparecen cuando fueron registradas. Valores de cada actividad conservan su fuente y unidad; los campos ausentes no se estiman.</p>
    </section> : null}
  </main>;
}
