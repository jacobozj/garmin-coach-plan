import Link from "next/link";
import { apiFetch, type ActivityDetail } from "../../api";

export const dynamic = "force-dynamic";

function metric(value: number | null, unit: string) {
  return value == null ? "Sin datos" : `${value.toLocaleString("es-CO", { maximumFractionDigits: 1 })} ${unit}`;
}

export default async function ActivityPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const result = await apiFetch<ActivityDetail>(`/api/activities/${encodeURIComponent(id)}`).catch(() => null);
  const activity = result?.activity;

  return <main className="shell detail-shell">
    <header className="topbar"><Link className="brand-name" href="/">Garmin Coach</Link><span className="topbar-tag">Detalle de actividad</span></header>
    <Link className="back-link" href="/#history-title">← Volver a actividades</Link>
    {!activity ? <div className="empty-state"><h1>No se pudo abrir esta actividad</h1><p>Comprueba que la API esté activa y que la actividad siga en tu historial.</p></div> : <>
      <div className="detail-heading">
        <span className="sport-pill">{activity.type ?? "Otro deporte"}</span>
        <h1>{activity.name}</h1>
        <p>{activity.local_date ? new Intl.DateTimeFormat("es-CO", { dateStyle: "full", timeZone: "UTC" }).format(new Date(`${activity.local_date}T12:00:00Z`)) : "Fecha no disponible"}</p>
        {result.mode === "demo" ? <p>Datos de demostración</p> : null}
      </div>
      <section aria-label="Datos registrados" className="detail-metrics">
        <div><span>Distancia</span><strong>{activity.distance_meters == null ? "Sin datos" : metric(activity.distance_meters / 1000, "km")}</strong></div>
        <div><span>Duración</span><strong>{activity.duration_seconds == null ? "Sin datos" : metric(activity.duration_seconds / 60, "min")}</strong></div>
        <div><span>Tiempo en movimiento</span><strong>{activity.metrics.moving_duration_seconds == null ? "Sin datos" : metric(activity.metrics.moving_duration_seconds / 60, "min")}</strong></div>
        <div><span>Frecuencia cardiaca media</span><strong>{metric(activity.metrics.avg_hr_bpm, "lpm")}</strong></div>
        <div><span>Frecuencia cardiaca máxima</span><strong>{metric(activity.metrics.max_hr_bpm, "lpm")}</strong></div>
        <div><span>Calorías</span><strong>{metric(activity.metrics.calories, "kcal")}</strong></div>
      </section>
      <p className="detail-note">Se muestran los valores disponibles en la última sincronización. La ausencia de un dato no implica que la actividad carezca de él en Garmin.</p>
    </>}
  </main>;
}
