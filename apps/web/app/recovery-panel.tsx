import type { RecoveryDay, RecoveryPage } from "./api";
import { SleepTrend } from "./sleep-trend";

const dateFormatter = new Intl.DateTimeFormat("es-CO", {
  weekday: "short", day: "numeric", month: "short", timeZone: "UTC",
});

function dayLabel(day: string) {
  return dateFormatter.format(new Date(`${day}T12:00:00Z`));
}

function sleepTime(seconds: number | undefined) {
  if (seconds == null) return "—";
  const minutes = Math.round(seconds / 60);
  return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")}`;
}

function dayCell(day: RecoveryDay) {
  const sleep = day.metrics.sleep_seconds?.value;
  const score = day.metrics.sleep_score?.value;
  const heartRate = day.metrics.resting_heart_rate_bpm?.value;
  const measured = Object.keys(day.metrics).length > 0;
  return (
    <li className="recovery-day" key={day.date}>
      <time dateTime={day.date}>{dayLabel(day.date)}</time>
      {measured ? <>
        <strong className="recovery-duration">{sleepTime(sleep)}</strong>
        <span className="recovery-day-label">Sueño</span>
        <div className="recovery-day-detail"><span>Puntuación</span><b>{score ?? "—"}</b></div>
        <div className="recovery-day-detail"><span>Pulso reposo</span><b>{heartRate == null ? "—" : `${heartRate} lpm`}</b></div>
      </> : <p className="recovery-no-data">Sin datos guardados</p>}
    </li>
  );
}

export function RecoveryPanel({ data, trend }: { data: RecoveryPage | null; trend: RecoveryPage | null }) {
  return (
    <section className="recovery-section" aria-labelledby="recovery-title">
      <div className="recovery-heading">
        <div><h2 id="recovery-title">Sueño reciente</h2><p>Duración, puntuación y pulso en reposo cuando Garmin los entrega.</p></div>
        {data ? <span>{data.days_with_data} de {data.days.length} noches con datos · {data.mode === "demo" ? "Demostración" : "Garmin"}</span> : null}
      </div>
      {!data ? <p className="recovery-empty">No se pudo cargar la recuperación guardada. Si acabas de actualizar la aplicación, reinicia la API y vuelve a cargar la página.</p>
        : data.days_with_data === 0 ? <p className="recovery-empty">Aún no hay datos de sueño guardados para estos días. Sincroniza para consultar lo que Garmin tenga disponible.</p>
        : <ol className="recovery-days">{[...data.days].reverse().map(dayCell)}</ol>}
      {data && data.days_with_data > 0 ? <p className="recovery-footnote">Un guion indica que esa métrica no está disponible. Las noches sin registro no se cuentan como cero.</p> : null}
      <SleepTrend data={trend} />
    </section>
  );
}
