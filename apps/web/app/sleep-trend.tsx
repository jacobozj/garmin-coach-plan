import type { RecoveryPage } from "./api";

const BASELINE = 100;
const CHART_HEIGHT = 88;

function hours(seconds: number) {
  const minutes = Math.round(seconds / 60);
  return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")}`;
}

export function SleepTrend({ data }: { data: RecoveryPage | null }) {
  if (!data) return <p className="recovery-trend-empty">No se pudo cargar la tendencia guardada.</p>;

  const durations = data.days.map((day) => day.metrics.sleep_seconds?.value ?? null);
  const available = durations.filter((value): value is number => value !== null);
  if (available.length === 0) {
    return <p className="recovery-trend-empty">Todavía no hay duración de sueño suficiente para mostrar una tendencia de 28 días.</p>;
  }

  const scaleHours = Math.max(12, Math.ceil(Math.max(...available) / 3600));
  const average = available.reduce((sum, value) => sum + value, 0) / available.length;

  return (
    <figure className="sleep-trend">
      <figcaption>
        <div><h3>Duración en 28 días</h3><p>{available.length} de {data.days.length} noches con duración registrada</p></div>
        <div className="sleep-trend-average"><span>Media de esas noches</span><strong>{hours(average)}</strong></div>
      </figcaption>
      <svg className="sleep-trend-chart" viewBox="0 0 560 110" role="img" aria-label={`Duración de sueño registrada en ${available.length} de ${data.days.length} noches. Escala de cero a ${scaleHours} horas. Los días sin dato quedan vacíos.`}>
        <line x1="0" y1={BASELINE} x2="560" y2={BASELINE} stroke="#b8ccce" />
        {durations.map((value, index) => {
          const x = index * 20 + 4;
          if (value === null) return <line key={data.days[index].date} x1={x} y1={BASELINE - 2} x2={x + 12} y2={BASELINE - 2} stroke="#c4d3d5" strokeWidth="2" />;
          const height = value === 0 ? 2 : Math.max(2, value / (scaleHours * 3600) * CHART_HEIGHT);
          return <rect key={data.days[index].date} x={x} y={BASELINE - height} width="12" height={height} fill="#0a7480" />;
        })}
      </svg>
      <div className="sleep-trend-axis"><span>{data.start_date}</span><span>0–{scaleHours} h</span><span>{data.end_date}</span></div>
      <ol className="sr-only">{data.days.map((day, index) => <li key={day.date}>{day.date}: {durations[index] === null ? "sin duración registrada" : hours(durations[index])}</li>)}</ol>
    </figure>
  );
}
