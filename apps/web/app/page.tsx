import Link from "next/link";
import { apiFetch, type ActivityPage, type AnalyticsSummary, type CacheStatus, type ConnectionStatus, type GarminMetricsPage, type GarminMetricsSyncJob, type RecoveryJob, type RecoveryPage, type SyncJob } from "./api";
import { startHistorySync, startOlderRecoverySync, startSync } from "./actions";
import { OverviewPanel } from "./overview-panel";
import { RecoveryPanel } from "./recovery-panel";
import { GarminMetricsPanel } from "./garmin-metrics-panel";
import { Refresh } from "./refresh";
import { sportName, sportNames } from "./sports";

export const dynamic = "force-dynamic";

function duration(seconds: number | null) {
  if (seconds == null) return "—";
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.round((seconds % 3600) / 60);
  return hours ? `${hours} h ${String(minutes).padStart(2, "0")} min` : `${minutes} min`;
}

function distance(meters: number | null) {
  return meters == null ? "—" : `${(meters / 1000).toLocaleString("es-CO", { maximumFractionDigits: 1 })} km`;
}

function lastUpdated(instant: string | null, zone: string) {
  if (!instant) return "sin sincronización completada";
  return new Intl.DateTimeFormat("es-CO", { dateStyle: "medium", timeStyle: "short", timeZone: zone }).format(new Date(instant));
}

type SearchParams = { sync?: string; recovery?: string; metric_job?: string; recovery_backfill?: string; error?: string; offset?: string; search?: string; sport?: string; from_date?: string; to_date?: string };

function localDateInZone(zone: string) {
  const values = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
    timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(new Date()).map((part) => [part.type, part.value]));
  return `${values.year}-${values.month}-${values.day}`;
}

export default async function Home({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const offset = Math.max(0, Number.parseInt(params.offset ?? "0", 10) || 0);
  const filters = new URLSearchParams({ offset: String(offset), limit: "20" });
  for (const key of ["search", "sport", "from_date", "to_date"] as const) {
    if (params[key]) filters.set(key, params[key]);
  }
  const filtered = Boolean(params.search || params.sport || params.from_date || params.to_date);
  const invalidRange = Boolean(params.from_date && params.to_date && params.from_date > params.to_date);
  const pageHref = (newOffset: number) => {
    const query = new URLSearchParams(filters);
    query.set("offset", String(newOffset));
    return `/?${query.toString()}#history-title`;
  };
  const [pageResult, jobResult, recoveryResult, recentRecoveryResult, recoveryTrendResult, connectionResult, cacheStatusResult, overviewResult, metricJobResult, garminMetricsResult] = await Promise.allSettled([
    invalidRange ? Promise.resolve(null) : apiFetch<ActivityPage>(`/api/activities?${filters.toString()}`),
    params.sync ? apiFetch<SyncJob>(`/api/sync/${encodeURIComponent(params.sync)}`) : Promise.resolve(null),
    params.recovery ? apiFetch<RecoveryJob>(`/api/recovery/sync/${encodeURIComponent(params.recovery)}`) : Promise.resolve(null),
    apiFetch<RecoveryPage>("/api/recovery/recent?days=7"),
    apiFetch<RecoveryPage>("/api/recovery/recent?days=28"),
    apiFetch<ConnectionStatus>("/api/connection"),
    apiFetch<CacheStatus>("/api/cache-status"),
    apiFetch<AnalyticsSummary>("/api/analytics/summary"),
    params.metric_job ? apiFetch<GarminMetricsSyncJob>(`/api/garmin-metrics/sync/${encodeURIComponent(params.metric_job)}`) : Promise.resolve(null),
    apiFetch<GarminMetricsPage>("/api/garmin-metrics/recent?days=14"),
  ]);
  const page = pageResult.status === "fulfilled" ? pageResult.value : null;
  const job = jobResult.status === "fulfilled" ? jobResult.value : null;
  const recoveryJob = recoveryResult.status === "fulfilled" ? recoveryResult.value : null;
  const recentRecovery = recentRecoveryResult.status === "fulfilled" ? recentRecoveryResult.value : null;
  const recoveryTrend = recoveryTrendResult.status === "fulfilled" ? recoveryTrendResult.value : null;
  const connection = connectionResult.status === "fulfilled" ? connectionResult.value : null;
  const cacheStatus = cacheStatusResult.status === "fulfilled" ? cacheStatusResult.value : null;
  const overview = overviewResult.status === "fulfilled" ? overviewResult.value : null;
  const metricJob = metricJobResult.status === "fulfilled" ? metricJobResult.value : null;
  const garminMetrics = garminMetricsResult.status === "fulfilled" ? garminMetricsResult.value : null;
  const active = job?.status === "queued" || job?.status === "running" || recoveryJob?.status === "queued" || recoveryJob?.status === "running" || metricJob?.status === "queued" || metricJob?.status === "running";
  const metricsEnd = localDateInZone(garminMetrics?.timezone ?? process.env.APP_TIMEZONE ?? "America/Bogota");
  const metricsEndDate = new Date(`${metricsEnd}T12:00:00Z`);
  metricsEndDate.setUTCDate(metricsEndDate.getUTCDate() - 13);
  const metricsStart = `${metricsEndDate.getUTCFullYear()}-${String(metricsEndDate.getUTCMonth() + 1).padStart(2, "0")}-${String(metricsEndDate.getUTCDate()).padStart(2, "0")}`;

  return (
    <main className="shell" id="main-content">
      <header className="topbar">
        <div className="brand-mark" aria-hidden="true"><span /><span /><span /></div>
        <div className="brand-name">Garmin Coach</div>
        <nav className="topbar-nav" aria-label="Navegación principal"><Link href="/plan">Plan</Link><Link href="/workouts">Workouts</Link><Link href="/executions">Ejecuciones</Link><Link href="/reports">Reportes</Link><Link href="/profile">Perfil</Link><span className="topbar-tag">Tu espacio de entrenamiento</span></nav>
      </header>

      <section className="hero" aria-labelledby="page-title">
        <div className="hero-copy">
          <p className="section-kicker">Historial deportivo</p>
          <h1 id="page-title">Cada sesión cuenta.</h1>
          <p>Tu entrenamiento en un solo lugar, con el contexto necesario para entender cómo avanzas. La actualización habitual trae actividades recientes y datos de recuperación.</p>
          <div className="sync-actions">
            <form action={startSync}>
              <button className="sync-button" type="submit">Actualizar datos recientes</button>
            </form>
            <details className="sync-options">
              <summary>Completar o ampliar el historial</summary>
              <div className="sync-options-list">
                <form action={startHistorySync}>
                  <button className="sync-button sync-button-secondary" type="submit">Completar historial de actividades</button>
                  <p>Busca sesiones anteriores; puede tardar y se puede reanudar.</p>
                </form>
                <form action={startOlderRecoverySync}>
                  <button className="sync-button sync-button-secondary" type="submit">Ampliar historial de recuperación</button>
                  <p>Busca datos de recuperación anteriores a la cobertura actual.</p>
                </form>
              </div>
            </details>
          </div>
        </div>
        <div className="hero-summary" aria-label="Resumen del historial">
          <span className="summary-label">{filtered ? "Actividades encontradas" : "Actividades guardadas"}</span>
          <strong>{page?.total ?? "—"}</strong>
          <span className="summary-caption">{page?.mode === "demo" ? "Datos de demostración" : page ? "Datos de Garmin" : "API sin conexión"}</span>
          <div className="summary-lines" aria-hidden="true"><i /><i /><i /><i /><i /><i /><i /><i /><i /><i /><i /><i /></div>
        </div>
      </section>

      <section className="connection-panel" aria-label="Conexión con Garmin">
        <span className={`connection-indicator ${connection?.mode === "real" && connection.garmin_tokens_present ? "has-tokens" : ""}`} aria-hidden="true" />
        <div>
          <h2>{connection?.mode === "demo" ? "Modo de demostración" : connection?.garmin_tokens_present ? "Cuenta Garmin preparada" : "Conecta tu cuenta Garmin"}</h2>
          <p>{connection?.mode === "demo" ? "Las sesiones que ves son sintéticas. Puedes probar la interfaz sin usar tu cuenta." : connection?.garmin_tokens_present ? "Hay tokens locales. Sincroniza para comprobar la lectura; si caducaron, vuelve a autenticarte." : "En la terminal del proyecto ejecuta .\\scripts\\connect-garmin.ps1 y reinicia la API. Tus credenciales no se guardan en esta web."}</p>
          {connection?.mode === "real" ? <small>MCP local: {connection.mcp_connecting ? "conectando" : connection.mcp_ready ? "iniciado" : "no disponible"}</small> : null}
          {cacheStatus ? <small>Última actualización: actividades {lastUpdated(cacheStatus.activities_last_success, cacheStatus.timezone)}; sueño {lastUpdated(cacheStatus.recovery_last_success, cacheStatus.timezone)}.</small> : null}
        </div>
      </section>

      {params.error === "sync" ? <p className="notice error" role="alert">No se pudo iniciar la sincronización. Comprueba que la API esté disponible.</p> : null}
      {params.error === "history" ? <p className="notice error" role="alert">No se pudo iniciar la revisión histórica. Puede haber otra sincronización activa; comprueba el estado e inténtalo de nuevo.</p> : null}
      {params.error === "recovery-backfill" ? <p className="notice error" role="alert">No se pudo ampliar el historial de sueño. Completa primero la sincronización inicial y comprueba que haya actividades con fecha.</p> : null}
      {params.error === "garmin-metrics" ? <p className="notice error" role="alert">No se pudo iniciar la sincronización de métricas Garmin. Comprueba las fechas y el estado de conexión local.</p> : null}
      {params.recovery_backfill === "complete" ? <p className="notice" role="status">La recuperación ya cubre hasta la fecha de la actividad más antigua guardada.</p> : null}
      {job ? <p className="notice" role="status">{job.full_history ? "Revisión histórica" : "Sincronización reciente"} de actividades: {job.status === "succeeded" ? "completada" : job.status === "needs_auth" ? "requiere conectar Garmin" : job.status === "partial" ? "interrumpida; puedes reintentar" : "en curso"}. {job.processed_count} actividades procesadas en {job.page_count} páginas. {job.oldest_date_reached ? `Fecha más antigua alcanzada: ${job.oldest_date_reached}.` : "Aún no hay una fecha de actividad disponible."}</p> : null}
      {job?.last_error ? <p className="notice error">{job.last_error}</p> : null}
      {recoveryJob ? <p className="notice" role="status">Recuperación diaria: {recoveryJob.status === "succeeded" ? "completada" : recoveryJob.status === "needs_auth" ? "requiere conectar Garmin" : recoveryJob.status === "partial" ? "interrumpida; puedes reintentar" : "en curso"}. {recoveryJob.processed_days} días revisados entre {recoveryJob.start_date} y {recoveryJob.end_date}.</p> : null}
      {recoveryJob?.last_error ? <p className="notice error">{recoveryJob.last_error}</p> : null}
      <Refresh active={active} />

      <OverviewPanel data={overview} />
      <RecoveryPanel data={recentRecovery} trend={recoveryTrend} />
      <GarminMetricsPanel data={garminMetrics} job={metricJob} startDate={metricsStart} endDate={metricsEnd} />

      <section className="history" aria-labelledby="history-title">
        <div className="section-heading"><div><p className="section-kicker">Registro</p><h2 id="history-title">Actividades recientes</h2></div><div className="section-heading-actions"><Link className="compare-entry" href="/activities/compare">Comparar actividades</Link><span>{page?.total ?? 0} en el historial</span></div></div>
        {invalidRange ? <p className="notice error" role="alert">La fecha inicial debe ser anterior o igual a la fecha final.</p> : null}
        <form className="history-filters" action="/" method="get">
          <label>Buscar por nombre<input name="search" autoComplete="off" defaultValue={params.search ?? ""} maxLength={100} placeholder="Ej. carrera…" /></label>
          <label>Deporte<select name="sport" autoComplete="off" defaultValue={params.sport ?? ""}>
            <option value="">Todos</option>
            {Object.entries(sportNames).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select></label>
          <label>Desde<input name="from_date" autoComplete="off" type="date" defaultValue={params.from_date ?? ""} /></label>
          <label>Hasta<input name="to_date" autoComplete="off" type="date" defaultValue={params.to_date ?? ""} /></label>
          <button type="submit">Aplicar filtros</button>
          {filtered ? <Link href="/#history-title">Limpiar</Link> : null}
        </form>
        {!page ? invalidRange ? null : <div className="empty-state"><h3>La API no responde</h3><p>Inicia el backend y vuelve a cargar esta página. Tus datos guardados no se han borrado.</p></div> :
          page.activities.length === 0 ? <div className="empty-state"><h3>{filtered ? "No hay actividades con esos filtros" : "Tu historial empieza aquí"}</h3><p>{filtered ? "Prueba otro nombre, deporte o rango de fechas." : "Sincroniza para cargar actividades. En modo demo verás sesiones sintéticas."}</p></div> :
          <div className="activity-list">
            {page.activities.map((activity) => (
              <article className="activity-row" key={activity.id}>
                <span className="sport-pill">{sportName(activity.type)}</span>
                <div className="activity-main"><h3><Link href={`/activities/${encodeURIComponent(activity.id)}`}>{activity.name}</Link></h3><p>{activity.local_date ? new Intl.DateTimeFormat("es-CO", { dateStyle: "long", timeZone: "UTC" }).format(new Date(`${activity.local_date}T12:00:00Z`)) : "Fecha no disponible"}</p></div>
                <div className="activity-meta"><strong>{distance(activity.distance_meters)}</strong><span>{duration(activity.duration_seconds)}</span></div>
              </article>
            ))}
          </div>}
        {page && page.total > 0 ? <nav className="history-pagination" aria-label="Páginas de actividades">
          <span>Mostrando {page.offset + 1}–{Math.min(page.offset + page.activities.length, page.total)} de {page.total}</span>
          <div>{page.offset > 0 ? <Link href={pageHref(Math.max(0, page.offset - page.limit))}>Anterior</Link> : null}{page.offset + page.limit < page.total ? <Link href={pageHref(page.offset + page.limit)}>Siguiente</Link> : null}</div>
        </nav> : null}
      </section>
      <footer>Un espacio privado para entrenar con perspectiva.</footer>
    </main>
  );
}
