import type { ActivityPower } from "../../api";

function number(value: number | null, unit = ""): string {
  return value == null ? "Sin datos" : `${value.toLocaleString("es-CO", { maximumFractionDigits: 1 })}${unit ? ` ${unit}` : ""}`;
}

export function PowerSeries({ power }: { power: ActivityPower }) {
  const summary = power.summary;
  const valid = power.samples.map((sample) => ({ ...sample, time: new Date(sample.timestamp).getTime() }))
    .filter((sample) => Number.isFinite(sample.time) && Number.isFinite(sample.watts));
  const start = valid[0]?.time ?? 0;
  const end = valid[valid.length - 1]?.time ?? start;
  const maximum = Math.max(1, summary?.max_watts ?? 0);
  const x = (time: number) => 38 + ((time - start) / Math.max(1, end - start)) * 700;
  const y = (watts: number) => 177 - (watts / maximum) * 150;
  const sources = [...new Set(valid.map((sample) => sample.source))]
    .map((source) => source === "connect_iq" ? "Connect IQ (campo configurado)" : "Potencia FIT estándar");
  const curve = power.power_curve;
  const curveProvenance = curve?.source === "synthetic_fixture" ? "Fixture sintética" : "FIT original de Garmin";
  const curveFieldSource = curve?.selected_field_source === "connect_iq"
    ? "Garmin Connect IQ configurado"
    : curve?.selected_field_source === "fit_standard"
      ? "Potencia FIT estándar"
      : "Sin fuente de potencia";
  const curvePoints = curve?.points.filter((point) => point.max_average_watts != null) ?? [];
  const curveMax = Math.max(1, ...curvePoints.map((point) => point.max_average_watts ?? 0));
  const curveX = (seconds: number) => 28 + (Math.log(seconds) / Math.log(1200)) * 704;
  const curveY = (watts: number) => 166 - (watts / curveMax) * 136;
  const durationLabel = (seconds: number) => seconds < 60 ? `${seconds} s` : `${seconds / 60} min`;

  return <div className="power-series">
    {summary ? <>
      <dl className="power-metrics">
        <div><dt>Potencia media de muestras válidas</dt><dd>{number(summary.avg_watts, "W")}</dd></div>
        <div><dt>Máxima de muestras válidas</dt><dd>{number(summary.max_watts, "W")}</dd></div>
        <div><dt>Cobertura de registros FIT</dt><dd>{summary.sample_count.toLocaleString("es-CO")} / {summary.record_count.toLocaleString("es-CO")} ({number(summary.coverage_percent, "%")})</dd></div>
        <div><dt>Frecuencia observada</dt><dd>{number(summary.sample_frequency_hz, "Hz")}</dd></div>
      </dl>
      {valid.length > 0 ? <figure className="power-chart">
        <figcaption><strong>Potencia registrada</strong><span>{sources.join(" · ")} · FIT original del dispositivo</span></figcaption>
        <svg viewBox="0 0 760 210" role="img" aria-label={`Muestras de potencia: ${summary.sample_count} de ${summary.record_count} registros FIT, máximo ${number(summary.max_watts, "W")}`}>
          <line x1="38" y1="177" x2="738" y2="177" stroke="currentColor" opacity="0.35" />
          <line x1="38" y1="27" x2="38" y2="177" stroke="currentColor" opacity="0.35" />
          <text x="34" y="22" textAnchor="end">{number(summary.max_watts, "W")}</text>
          <text x="34" y="180" textAnchor="end">0</text>
          {valid.map((sample, index) => <circle key={`${sample.timestamp}-${index}`} cx={x(sample.time)} cy={y(sample.watts)} r="2.7" fill="var(--teal)" />)}
        </svg>
        <div className="power-chart-axis"><time dateTime={summary.first_timestamp ?? undefined}>{summary.first_timestamp ? new Date(summary.first_timestamp).toLocaleTimeString("es-CO", { timeZone: "UTC", hour: "2-digit", minute: "2-digit", second: "2-digit" }) : ""} UTC</time><time dateTime={summary.last_timestamp ?? undefined}>{summary.last_timestamp ? new Date(summary.last_timestamp).toLocaleTimeString("es-CO", { timeZone: "UTC", hour: "2-digit", minute: "2-digit", second: "2-digit" }) : ""} UTC</time></div>
        <p>Se muestran hasta 300 muestras sin interpolar. {summary.gap_count ? `${summary.gap_count} huecos detectados; la gráfica no representa esfuerzo continuo.` : "La frecuencia de muestreo procede de los timestamps recibidos."}</p>
      </figure> : <p>No hay muestras de potencia válidas para graficar.</p>}
      {summary.ambiguous_record_count > 0 ? <p className="power-footnote">{summary.ambiguous_record_count} registros con campos de potencia ambiguos se excluyeron.</p> : null}
      {summary.duplicate_timestamp_count > 0 ? <p className="power-footnote">{summary.duplicate_timestamp_count} registros con timestamp duplicado se excluyeron.</p> : null}
      <p className="power-footnote">La potencia normalizada no se calcula a partir de esta caché. El FIT original puede no incluir ediciones posteriores de Garmin Connect.</p>
    </> : null}
    {curve ? <section className="power-duration-curve" aria-labelledby="power-duration-title">
      <div className="power-duration-heading"><div><h3 id="power-duration-title">Curva potencia-duración</h3><p>Mejor promedio temporal por ventana; solo muestras FIT ya guardadas.</p></div><span>{curve.coverage_percent.toLocaleString("es-CO", { maximumFractionDigits: 1 })}% cobertura</span></div>
      <p className="power-footnote">Procedencia: {curveProvenance} · campo elegido: {curveFieldSource} · {curve.sample_count} muestras válidas de {curve.record_count} registros ({curve.coverage_percent.toLocaleString("es-CO", { maximumFractionDigits: 1 })}% cobertura) · {curve.excluded_source_sample_count} muestras de otra fuente excluidas · {curve.gap_count} huecos excluidos. {curve.method}</p>
      {curvePoints.length >= 2 ? <svg className="power-duration-chart" viewBox="0 0 760 190" role="img" aria-label="Curva de los mejores promedios de potencia por duración">
        <line x1="28" y1="166" x2="732" y2="166" stroke="currentColor" opacity=".35" />
        <line x1="28" y1="22" x2="28" y2="166" stroke="currentColor" opacity=".35" />
        <polyline points={curvePoints.map((point) => `${curveX(point.duration_seconds)},${curveY(point.max_average_watts ?? 0)}`).join(" ")} fill="none" stroke="var(--teal)" strokeWidth="3" />
        {curvePoints.map((point) => <circle key={point.duration_seconds} cx={curveX(point.duration_seconds)} cy={curveY(point.max_average_watts ?? 0)} r="4" fill="var(--teal)" />)}
      </svg> : null}
      <div className="power-duration-table-wrap"><table className="power-duration-table"><thead><tr><th>Ventana</th><th>Mejor promedio</th><th>Ventanas completas</th></tr></thead><tbody>{curve.points.map((point) => <tr key={point.duration_seconds}><th scope="row">{durationLabel(point.duration_seconds)}</th><td>{number(point.max_average_watts, "W")}</td><td>{point.qualifying_windows.toLocaleString("es-CO")}</td></tr>)}</tbody></table></div>
      {curve.invalid_sample_count || curve.duplicate_timestamp_count ? <p className="power-footnote">Excluidas: {curve.invalid_sample_count} muestras inválidas y {curve.duplicate_timestamp_count} timestamps duplicados.</p> : null}
    </section> : null}
    {power.developer_field_candidates.length ? <details className="power-field-candidates">
      <summary>Metadatos Connect IQ detectados ({power.developer_field_candidates.length})</summary>
      <p>{power.mode === "demo" ? "Metadatos y valores sintéticos de demostración; no representan una aplicación real." : "Para configurar un campo se usa Application ID, developer data index y número de campo; el nombre por sí solo no identifica el dato."}</p>
      <ul>{power.developer_field_candidates.map((field) => <li key={`${field.application_id}-${field.developer_data_index}-${field.field_definition_number}`}>
        <strong>{field.name ?? "Campo de desarrollador"}</strong>
        <dl>
          <div><dt>Application ID</dt><dd><code>{field.application_id ?? "No declarado"}</code></dd></div>
          <div><dt>Developer data index</dt><dd>{field.developer_data_index}</dd></div>
          <div><dt>Field definition number</dt><dd>{field.field_definition_number}</dd></div>
          <div><dt>Unidad / tipo</dt><dd>{field.units ?? "Sin unidad"} / {field.fit_base_type_id ?? "Sin tipo"}</dd></div>
        </dl>
      </li>)}</ul>
    </details> : null}
  </div>;
}
