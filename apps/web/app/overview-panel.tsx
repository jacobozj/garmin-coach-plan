import Link from "next/link";
import type { ActivityOverview } from "./api";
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

export function OverviewPanel({ data }: { data: ActivityOverview | null }) {
  const groups = new Map(data?.sports.map((item) => [item.sport, item]) ?? []);
  const sports = [...primarySports, ...[...groups.keys()].filter((sport) => !primarySports.includes(sport))];

  return <section className="overview-section" aria-labelledby="overview-title">
    <div className="overview-heading">
      <div><p className="section-kicker">Panorama</p><h2 id="overview-title">Tu actividad por deporte</h2></div>
      {data ? <p>{displayDate(data.start_date)}–{displayDate(data.end_date)} · {data.mode === "demo" ? "Demostración" : "Garmin"}</p> : null}
    </div>
    {!data ? <p className="overview-empty">No se pudo cargar el resumen guardado. Comprueba que la API esté activa.</p>
      : data.activity_count === 0 ? <p className="overview-empty">Aún no hay actividades guardadas en estos 28 días. Sincroniza para ver el volumen por deporte.</p>
      : <ul className="overview-grid">{sports.map((sport) => {
        const item = groups.get(sport);
        const count = item?.activity_count ?? 0;
        const distanceApplies = sport !== "strength_training" && sport !== "stretching";
        return <li className="overview-sport" key={sport}>
          <div className="overview-sport-top"><h3>{sportName(sport)}</h3><Link href={`/?sport=${encodeURIComponent(sport)}#history-title`}>Ver actividades<span className="sr-only"> de {sportName(sport)}</span></Link></div>
          <p className="overview-sport-count">{count} {count === 1 ? "actividad" : "actividades"}</p>
          {count > 0 ? <>
            <dl className="overview-values"><div><dt>Tiempo registrado</dt><dd>{displayDuration(item?.duration_seconds ?? null)}</dd></div>
              {distanceApplies ? <div><dt>Distancia registrada</dt><dd>{displayDistance(item?.distance_meters ?? null)}</dd></div> : null}</dl>
            <p className="overview-coverage">Cobertura: tiempo {item?.duration_count ?? 0}/{count}{distanceApplies ? ` · distancia ${item?.distance_count ?? 0}/${count}` : ""}</p>
          </> : <p className="overview-no-data">Sin sesiones en el período</p>}
        </li>;
      })}</ul>}
    {data && data.activity_count > 0 ? <p className="overview-footnote">Suma de valores registrados en la caché. Un guion indica ausencia de datos; las sesiones sin medición no cuentan como cero.</p> : null}
  </section>;
}
