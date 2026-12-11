import Link from "next/link";
import { apiFetch, type ActivityDetail, type ActivityPower, type ActivitySeries } from "../../api";
import { loadActivityDetail, loadActivitySplits, loadActivityPower, loadActivitySeries } from "./actions";
import { sportName } from "../../sports";
import { PowerSeries } from "./power-series";
import { ActivitySeriesCharts } from "./activity-series";

export const dynamic = "force-dynamic";

type Detail = Record<string, unknown>;
type Metric = { label: string; value: string };

function numeric(data: Detail, key: string): number | null {
  const value = data[key];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function formatted(value: number | null, unit: string, digits = 1): string {
  if (value == null) return "Sin datos";
  return [value.toLocaleString("es-CO", { maximumFractionDigits: digits }), unit].filter(Boolean).join(" ");
}

function duration(seconds: number | null): string {
  if (seconds == null) return "Sin datos";
  const minutes = Math.round(seconds / 60);
  return minutes >= 60 ? `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")} min` : `${minutes} min`;
}

function detailMetrics(detail: Detail, sport: string): { title: string; items: Metric[] }[] {
  const isRun = /run|correr|trot|carrera/i.test(sport);
  const isRide = /cycl|bik|cicl|mtb|bicic/i.test(sport);
  const metric = (key: string, label: string, unit: string, scale = 1): Metric | null => {
    const value = numeric(detail, key);
    return value == null ? null : { label, value: formatted(value * scale, unit) };
  };
  const speed = numeric(detail, "avg_speed_mps");
  const paceSeconds = speed != null && speed > 0 ? Math.round(1000 / speed) : null;
  const pace = paceSeconds == null ? null : { label: "Ritmo calculado", value: `${Math.floor(paceSeconds / 60)}:${String(paceSeconds % 60).padStart(2, "0")} min/km` };
  const groups = [
    { title: "Movimiento", items: [
      metric("elapsed_duration_seconds", "Tiempo transcurrido", "min", 1 / 60),
      metric("elevation_gain_meters", "Ascenso", "m"),
      metric("elevation_loss_meters", "Descenso", "m"),
      isRun ? pace : metric("avg_speed_mps", "Velocidad media", "km/h", 3.6),
      isRide ? metric("max_speed_mps", "Velocidad máxima", "km/h", 3.6) : null,
      metric("avg_cadence", "Cadencia media", ""),
      metric("max_cadence", "Cadencia máxima", ""),
      metric("lap_count", "Vueltas registradas", ""),
    ] },
    { title: "Frecuencia cardiaca", items: [
      metric("min_hr_bpm", "Mínima", "lpm"),
      metric("avg_hr_bpm", "Media", "lpm"),
      metric("max_hr_bpm", "Máxima", "lpm"),
    ] },
    { title: "Potencia", items: [
      metric("avg_power_watts", "Media", "W"),
      metric("normalized_power_watts", "Normalizada", "W"),
      metric("max_power_watts", "Máxima", "W"),
    ] },
    { title: "Carga y efecto", items: [
      metric("training_effect", "Efecto aeróbico", ""),
      metric("anaerobic_training_effect", "Efecto anaeróbico", ""),
      metric("training_load", "Carga de Garmin", ""),
    ] },
  ];
  return groups.map((group) => ({ ...group, items: group.items.filter((item): item is Metric => item !== null) })).filter((group) => group.items.length > 0);
}

function lapMetrics(lap: Detail, sport: string): Metric[] {
  const isRun = /run|correr|trot|carrera/i.test(sport);
  const metric = (key: string, label: string, unit: string, scale = 1): Metric | null => {
    const value = numeric(lap, key);
    return value == null ? null : { label, value: formatted(value * scale, unit) };
  };
  const speed = numeric(lap, "avg_speed_mps");
  const paceSeconds = speed != null && speed > 0 ? Math.round(1000 / speed) : null;
  const pace = paceSeconds == null ? null : {
    label: "Ritmo calculado",
    value: `${Math.floor(paceSeconds / 60)}:${String(paceSeconds % 60).padStart(2, "0")} min/km`,
  };
  return [
    metric("distance_meters", "Distancia", "km", 1 / 1000),
    metric("duration_seconds", "Duración", "min", 1 / 60),
    isRun ? pace : metric("avg_speed_mps", "Velocidad media", "km/h", 3.6),
    metric("avg_hr_bpm", "Pulso medio", "lpm"),
    metric("avg_power_watts", "Potencia media", "W"),
    metric("elevation_gain_meters", "Ascenso", "m"),
    metric("avg_cadence", "Cadencia", ""),
    metric("avg_swolf", "SWOLF", ""),
  ].filter((item): item is Metric => item !== null);
}

export default async function ActivityPage({ params, searchParams }: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ detail_error?: string; splits_error?: string; power_error?: string; series_error?: string }>;
}) {
  const { id } = await params;
  const { detail_error: detailError, splits_error: splitsError, power_error: powerError, series_error: seriesError } = await searchParams;
  const [result, power, series] = await Promise.all([
    apiFetch<ActivityDetail>(`/api/activities/${encodeURIComponent(id)}`).catch(() => null),
    apiFetch<ActivityPower>(`/api/activities/${encodeURIComponent(id)}/power`).catch(() => null),
    apiFetch<ActivitySeries>(`/api/activities/${encodeURIComponent(id)}/series`).catch(() => null),
  ]);
  const activity = result?.activity;
  const detail = activity?.detail ?? null;
  const groups = detail ? detailMetrics(detail, activity?.type ?? "") : [];
  const description = detail && typeof detail.description === "string" ? detail.description.trim() : "";

  return <main className="shell detail-shell" id="main-content">
    <header className="topbar"><Link className="brand-name" href="/">Garmin Coach</Link><span className="topbar-tag">Detalle de actividad</span></header>
    <Link className="back-link" href="/#history-title">← Volver a actividades</Link>
    {!activity ? <div className="empty-state"><h1>No se pudo abrir esta actividad</h1><p>Comprueba que la API esté activa y que la actividad siga en tu historial.</p></div> : <>
      <div className="detail-heading">
        <div className="detail-heading-meta"><span className="sport-pill">{sportName(activity.type)}</span><span className="detail-source">{result.mode === "demo" ? "Datos de demostración" : "Datos de Garmin"}</span></div>
        <h1>{activity.name}</h1>
        <p>{activity.local_date ? new Intl.DateTimeFormat("es-CO", { dateStyle: "full", timeZone: "UTC" }).format(new Date(`${activity.local_date}T12:00:00Z`)) : "Fecha no disponible"}</p>
      </div>
      <section aria-label="Resumen registrado" className="detail-metrics">
        <div><span>Distancia</span><strong>{formatted(activity.distance_meters == null ? null : activity.distance_meters / 1000, "km")}</strong></div>
        <div><span>Duración</span><strong>{duration(activity.duration_seconds)}</strong></div>
        <div><span>Tiempo en movimiento</span><strong>{duration(activity.metrics.moving_duration_seconds)}</strong></div>
        <div><span>Frecuencia cardiaca media</span><strong>{formatted(activity.metrics.avg_hr_bpm, "lpm")}</strong></div>
        <div><span>Frecuencia cardiaca máxima</span><strong>{formatted(activity.metrics.max_hr_bpm, "lpm")}</strong></div>
        <div><span>Calorías</span><strong>{formatted(activity.metrics.calories, "kcal")}</strong></div>
      </section>
      <section className="activity-detail-section" aria-labelledby="activity-detail-title">
        <div className="activity-detail-intro"><div><h2 id="activity-detail-title">Detalle ampliado</h2><p>Datos disponibles para esta actividad, guardados localmente después de consultarlos.</p></div>{activity.detail_loaded_at ? <span>Consultado {new Intl.DateTimeFormat("es-CO", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }).format(new Date(activity.detail_loaded_at))} UTC</span> : null}</div>
        {detailError === "1" ? <p className="detail-alert" role="alert">No se pudo consultar el detalle. El resumen guardado sigue disponible; inténtalo de nuevo cuando Garmin responda.</p> : null}
        {activity.detail_status === "unloaded" ? <div className="detail-callout"><p>El detalle aún no se ha consultado para esta actividad.</p><form action={loadActivityDetail}><input type="hidden" name="activity_id" value={id} /><button type="submit">Cargar detalle</button></form></div> : null}
        {activity.detail_status === "empty" ? <div className="detail-callout"><p>Garmin no devolvió datos adicionales para esta actividad.</p><span>El resumen permanece disponible arriba.</span></div> : null}
        {activity.detail_status === "loaded" && detail ? <>
          {description ? <div className="detail-description"><h3>Descripción</h3><p>{description}</p></div> : null}
          {groups.length ? <div className="detail-groups">{groups.map((group) => <section key={group.title} className="detail-group"><h3>{group.title}</h3><dl>{group.items.map((item) => <div key={item.label}><dt>{item.label}</dt><dd>{item.value}</dd></div>)}</dl></section>)}</div> : <p className="detail-callout">No hay métricas adicionales disponibles para esta actividad.</p>}
        </> : null}
      </section>
      <section className="activity-detail-section" aria-labelledby="activity-splits-title">
        <div className="activity-detail-intro"><div><h2 id="activity-splits-title">Vueltas</h2><p>Segmentos registrados por Garmin, guardados localmente después de consultarlos.</p></div>{activity.splits_loaded_at ? <span>Consultadas {new Intl.DateTimeFormat("es-CO", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }).format(new Date(activity.splits_loaded_at))} UTC</span> : null}</div>
        {splitsError === "1" ? <p className="detail-alert" role="alert">No se pudieron consultar las vueltas. Inténtalo de nuevo cuando Garmin responda.</p> : null}
        {activity.splits_status === "unloaded" ? <div className="detail-callout"><p>Las vueltas aún no se han consultado para esta actividad.</p><form action={loadActivitySplits}><input type="hidden" name="activity_id" value={id} /><button type="submit">Cargar vueltas</button></form></div> : null}
        {activity.splits_status === "empty" ? <div className="detail-callout"><p>Garmin no devolvió vueltas para esta actividad.</p><span>El resumen y el detalle permanecen disponibles.</span></div> : null}
        {activity.splits_status === "loaded" && activity.splits ? <ol className="lap-list">{activity.splits.laps.map((lap, index) => {
          const lapNumber = numeric(lap, "lap_number") ?? index + 1;
          const metrics = lapMetrics(lap, activity.type ?? "");
          const started = typeof lap.start_time_gmt === "string" ? new Date(lap.start_time_gmt) : null;
          return <li key={`${lapNumber}-${index}`} className="lap-card"><header><h3>Vuelta {lapNumber}</h3>{started && !Number.isNaN(started.valueOf()) ? <time dateTime={lap.start_time_gmt as string}>{new Intl.DateTimeFormat("es-CO", { timeStyle: "short", timeZone: "UTC" }).format(started)} UTC</time> : null}</header>{metrics.length ? <dl>{metrics.map((item) => <div key={item.label}><dt>{item.label}</dt><dd>{item.value}</dd></div>)}</dl> : <p>Sin métricas adicionales para esta vuelta.</p>}</li>;
        })}</ol> : null}
      </section>
      {power?.status !== "unsupported" && (activity.type === "road_biking" || activity.type === "mountain_biking" || activity.type === "cycling") ? <section className="activity-detail-section" aria-labelledby="activity-power-title">
        <div className="activity-detail-intro"><div><h2 id="activity-power-title">Potencia FIT</h2><p>Muestras estándar y campos Connect IQ identificados por aplicación y metadatos FIT originales.</p></div>{power?.loaded_at ? <span>Consultada {new Intl.DateTimeFormat("es-CO", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }).format(new Date(power.loaded_at))} UTC</span> : null}</div>
        {powerError === "1" ? <p className="detail-alert" role="alert">No se pudo completar la lectura FIT. La caché anterior permanece disponible; inténtalo de nuevo más tarde.</p> : null}
        {!power ? <p className="detail-callout">La serie de potencia no está disponible mientras la API no responda.</p> : null}
        {power?.status === "unloaded" ? <div className="detail-callout"><p>La potencia FIT todavía no se ha consultado para esta actividad. El archivo original se analiza en memoria; solo se guardan muestras de potencia identificadas.</p><form action={loadActivityPower}><input type="hidden" name="activity_id" value={id} /><button type="submit">Consultar potencia FIT</button></form></div> : null}
        {power?.status === "empty" ? <div className="detail-callout"><p>No hay muestras de potencia identificadas con la configuración actual. Los metadatos FIT detectados aparecen abajo.</p></div> : null}
        {power?.status === "loaded" || power?.status === "empty" ? <PowerSeries power={power} /> : null}
      </section> : null}
      <section className="activity-detail-section" aria-labelledby="activity-series-title">
        <div className="activity-detail-intro"><div><h2 id="activity-series-title">Series FIT</h2><p>Pulso, cadencia, velocidad, altitud, distancia y potencia estándar si el archivo contiene muestras.</p></div>{series?.loaded_at ? <span>Consultadas {new Intl.DateTimeFormat("es-CO", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }).format(new Date(series.loaded_at))} UTC</span> : null}</div>
        {seriesError === "1" ? <p className="detail-alert" role="alert">No se pudieron leer las series FIT. La caché anterior permanece disponible; inténtalo de nuevo más tarde.</p> : null}
        {!series ? <p className="detail-callout">Las series no están disponibles mientras la API no responda.</p> : null}
        {series?.status === "unloaded" ? <div className="detail-callout"><p>Las series todavía no se han consultado. Se solicitará el FIT original y solo se guardarán campos estándar seleccionados, sin coordenadas.</p><form action={loadActivitySeries}><input type="hidden" name="activity_id" value={id} /><button type="submit">Consultar series FIT</button></form></div> : null}
        {series?.status === "loaded" || series?.status === "empty" ? <ActivitySeriesCharts series={series} /> : null}
        {series && (series.status === "loaded" || series.status === "empty") ? <form action={loadActivitySeries}><input type="hidden" name="activity_id" value={id} /><button type="submit">Actualizar series FIT</button></form> : null}
      </section>
      <p className="detail-note">Solo se muestran campos presentes en los datos recibidos. Algunas métricas dependen del dispositivo y de los sensores usados.</p>
    </>}
  </main>;
}
