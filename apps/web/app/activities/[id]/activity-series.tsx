import type { ActivitySeries, ActivitySeriesMetric, ActivitySeriesSample } from "../../api";

const labels: Record<string, { label: string; unit: string; factor: number }> = {
  heart_rate: { label: "Frecuencia cardiaca", unit: "lpm", factor: 1 },
  cadence: { label: "Cadencia", unit: "rpm", factor: 1 },
  speed: { label: "Velocidad", unit: "km/h", factor: 3.6 },
  altitude: { label: "Altitud", unit: "m", factor: 1 },
  distance: { label: "Distancia recorrida", unit: "km", factor: 0.001 },
  power: { label: "Potencia FIT estándar", unit: "W", factor: 1 },
};

function number(value: number, unit: string): string {
  return `${value.toLocaleString("es-CO", { maximumFractionDigits: 1 })} ${unit}`;
}

function time(value: string | null): string {
  if (!value) return "";
  return new Intl.DateTimeFormat("es-CO", {
    timeZone: "UTC", hour: "2-digit", minute: "2-digit", second: "2-digit",
  }).format(new Date(value));
}

function Chart({ name, metric, records }: { name: string; metric: ActivitySeriesMetric; records: number }) {
  const definition = labels[name];
  if (!definition || metric.samples.length === 0) return null;
  const samples = [...metric.samples].sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp));
  const points: (ActivitySeriesSample & { time: number; display: number })[] = samples.map((sample) => ({
    ...sample,
    time: Date.parse(sample.timestamp),
    display: sample.value * definition.factor,
  })).filter((sample) => Number.isFinite(sample.time) && Number.isFinite(sample.display));
  if (!points.length) return null;
  const firstTime = points[0].time;
  const lastTime = points[points.length - 1].time;
  const values = points.map((point) => point.display);
  const minValue = Math.min(...values);
  const maxValue = Math.max(...values);
  const range = maxValue - minValue || Math.max(1, Math.abs(maxValue) * 0.05);
  const x = (value: number) => 52 + ((value - firstTime) / Math.max(1, lastTime - firstTime)) * 686;
  const y = (value: number) => 164 - ((value - minValue) / range) * 128;
  const coverage = records ? `${metric.sample_count.toLocaleString("es-CO")} / ${records.toLocaleString("es-CO")} (${metric.coverage_percent.toLocaleString("es-CO", { maximumFractionDigits: 1 })}%)` : "Sin registros FIT";

  return <figure className="activity-series-chart">
    <figcaption><strong>{definition.label}</strong><span>{coverage} · {definition.unit}</span></figcaption>
    <svg viewBox="0 0 760 184" role="img" aria-label={`${definition.label}: ${coverage}`}>
      <line x1="52" y1="164" x2="738" y2="164" stroke="currentColor" opacity=".35" />
      <line x1="52" y1="24" x2="52" y2="164" stroke="currentColor" opacity=".35" />
      <text x="46" y="28" textAnchor="end">{number(maxValue, definition.unit)}</text>
      <text x="46" y="167" textAnchor="end">{number(minValue, definition.unit)}</text>
      {points.length > 1 ? <polyline
        points={points.map((point) => `${x(point.time)},${y(point.display)}`).join(" ")}
        fill="none" stroke="var(--teal)" strokeWidth="2.5" /> : null}
      {points.map((point, index) => <circle key={`${point.timestamp}-${index}`} cx={x(point.time)} cy={y(point.display)} r="3.2" fill="var(--teal)">
        <title>{`${time(point.timestamp)} UTC · ${number(point.display, definition.unit)}`}</title>
      </circle>)}
    </svg>
    <div className="activity-series-axis"><time dateTime={points[0].timestamp}>{time(points[0].timestamp)} UTC</time><time dateTime={points[points.length - 1].timestamp}>{time(points[points.length - 1].timestamp)} UTC</time></div>
    {metric.ambiguous_record_count || metric.duplicate_timestamp_count ? <p className="activity-series-note">Excluidas: {metric.ambiguous_record_count} registros ambiguos y {metric.duplicate_timestamp_count} timestamps duplicados.</p> : null}
  </figure>;
}

export function ActivitySeriesCharts({ series }: { series: ActivitySeries }) {
  const metrics = series.metrics ?? {};
  const visible = Object.entries(metrics).filter(([name, metric]) => labels[name] && metric.sample_count > 0);
  const missing = Object.keys(labels).filter((name) => !metrics[name] || metrics[name].sample_count === 0);
  if (series.status === "empty") {
    return <div className="detail-callout"><p>{series.record_count ? "El FIT no contiene muestras de las métricas estándar reconocidas." : "No hay un flujo de registros FIT disponible para esta actividad."}</p><span>No se estiman valores ni se convierten vueltas en muestras.</span></div>;
  }
  return <div className="activity-series-results">
    <p className="activity-series-source">Fuente: FIT original del dispositivo · {series.record_count?.toLocaleString("es-CO")} registros · las ediciones posteriores de Garmin Connect pueden no aparecer en ese archivo.</p>
    <div className="activity-series-grid">{visible.map(([name, metric]) => <Chart key={name} name={name} metric={metric} records={series.record_count ?? 0} />)}</div>
    {missing.length ? <p className="activity-series-missing">Sin muestras: {missing.map((name) => labels[name].label.toLocaleLowerCase("es-CO")).join(", ")}.</p> : null}
  </div>;
}
