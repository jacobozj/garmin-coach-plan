import { apiFetch, type ActivityPage, type ConnectionStatus, type SyncJob } from "./api";
import { startSync } from "./actions";
import { Refresh } from "./refresh";

export const dynamic = "force-dynamic";

const sportName: Record<string, string> = {
  cycling: "Ciclismo", road_biking: "Ruta", mountain_biking: "MTB",
  running: "Running", strength_training: "Fuerza", stretching: "Estiramientos",
};

function duration(seconds: number | null) {
  if (seconds == null) return "—";
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.round((seconds % 3600) / 60);
  return hours ? `${hours} h ${String(minutes).padStart(2, "0")} min` : `${minutes} min`;
}

function distance(meters: number | null) {
  return meters == null ? "—" : `${(meters / 1000).toLocaleString("es-CO", { maximumFractionDigits: 1 })} km`;
}

export default async function Home({ searchParams }: { searchParams: Promise<{ sync?: string; error?: string }> }) {
  const params = await searchParams;
  const [pageResult, jobResult, connectionResult] = await Promise.allSettled([
    apiFetch<ActivityPage>("/api/activities?limit=20"),
    params.sync ? apiFetch<SyncJob>(`/api/sync/${encodeURIComponent(params.sync)}`) : Promise.resolve(null),
    apiFetch<ConnectionStatus>("/api/connection"),
  ]);
  const page = pageResult.status === "fulfilled" ? pageResult.value : null;
  const job = jobResult.status === "fulfilled" ? jobResult.value : null;
  const connection = connectionResult.status === "fulfilled" ? connectionResult.value : null;
  const active = job?.status === "queued" || job?.status === "running";

  return (
    <main className="shell">
      <header className="topbar">
        <div className="brand-mark" aria-hidden="true"><span /><span /><span /></div>
        <div className="brand-name">Garmin Coach</div>
        <span className="topbar-tag">Tu espacio de entrenamiento</span>
      </header>

      <section className="hero" aria-labelledby="page-title">
        <div className="hero-copy">
          <p className="section-kicker">Historial deportivo</p>
          <h1 id="page-title">Cada sesión cuenta.</h1>
          <p>Tu entrenamiento en un solo lugar, con el contexto necesario para entender cómo avanzas.</p>
          <form action={startSync}><button className="sync-button" type="submit">Sincronizar actividades <span aria-hidden="true">↗</span></button></form>
        </div>
        <div className="hero-summary" aria-label="Resumen del historial">
          <span className="summary-label">Actividades guardadas</span>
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
          {connection?.mode === "real" ? <small>MCP local: {connection.mcp_ready ? "iniciado" : "no disponible"}</small> : null}
        </div>
      </section>

      {params.error === "sync" ? <p className="notice error" role="alert">No se pudo iniciar la sincronización. Comprueba que la API esté disponible.</p> : null}
      {job ? <p className="notice" role="status">Sincronización: {job.status === "succeeded" ? "completada" : job.status === "needs_auth" ? "requiere conectar Garmin" : job.status === "partial" ? "interrumpida; puedes reintentar" : "en curso"}. {job.processed_count} actividades procesadas.</p> : null}
      {job?.last_error ? <p className="notice error">{job.last_error}</p> : null}
      <Refresh active={active} />

      <section className="history" aria-labelledby="history-title">
        <div className="section-heading"><div><p className="section-kicker">Registro</p><h2 id="history-title">Actividades recientes</h2></div><span>{page?.total ?? 0} en el historial</span></div>
        {!page ? <div className="empty-state"><h3>La API no responde</h3><p>Inicia el backend y vuelve a cargar esta página. Tus datos guardados no se han borrado.</p></div> :
          page.activities.length === 0 ? <div className="empty-state"><h3>Tu historial empieza aquí</h3><p>Sincroniza para cargar actividades. En modo demo verás sesiones sintéticas.</p></div> :
          <div className="activity-list">
            {page.activities.map((activity) => (
              <article className="activity-row" key={activity.id}>
                <span className="sport-pill">{sportName[activity.type ?? ""] ?? activity.type ?? "Otro deporte"}</span>
                <div className="activity-main"><h3>{activity.name}</h3><p>{activity.local_date ? new Intl.DateTimeFormat("es-CO", { dateStyle: "long", timeZone: "UTC" }).format(new Date(`${activity.local_date}T12:00:00Z`)) : "Fecha no disponible"}</p></div>
                <div className="activity-meta"><strong>{distance(activity.distance_meters)}</strong><span>{duration(activity.duration_seconds)}</span></div>
              </article>
            ))}
          </div>}
      </section>
      <footer>Un espacio privado para entrenar con perspectiva.</footer>
    </main>
  );
}
