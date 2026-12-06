# Métricas analíticas locales

`GET /api/analytics/summary` agrega la caché local en un período inclusivo. Envía `from_date` y `to_date` juntas o ninguna. Sin fechas, usa los 28 días que terminan en la actividad sintética más reciente en demo o en la fecha local configurada en modo real. La respuesta identifica modo, fuente y zona horaria.

Las claves de disciplina son `road_biking`, `mountain_biking`, `running`, `strength_training` y `stretching`; alias Garmin como `cycling`, `trail_running`, `treadmill_running`, `strength` y `mobility` se agregan a esas claves. Las métricas de duración y distancia incluyen valor, unidad, actividades con muestra válida, actividades elegibles, cobertura y fuente. Los valores sin muestra son `null`; la suma opera sobre resúmenes por actividad, no sobre registros de sensor.

Para running, `recorded_duration_pace_seconds_per_km` divide la duración total registrada por la distancia total registrada de actividades que tienen ambos valores positivos. Es un promedio ponderado por distancia y no representa ritmo en movimiento. La respuesta incluye `basis`, `source` e `interpretation`.

Las ejecuciones manuales de fuerza y movilidad se agregan desde `exercise_execution_logs`, separadas de las actividades de Garmin y de las sesiones planificadas. Se filtran por cuenta y `local_date` inclusiva; el `activity_count` sigue contando únicamente actividades. `execution_session_count` y `executed_set_count` cuentan los registros y series manuales de fuerza. `executed_set_volume` suma `load_kg × repetitions` solo para series que contienen ambos valores; la carga cero es válida, y los datos parciales reducen la cobertura (series válidas / todas las series). Si ninguna serie tiene ambos valores, el volumen es `null`. Para movilidad, `execution_session_count`, `execution_exercise_count` y `execution_duration_seconds` informan sesiones, ejercicios y suma de duraciones conocidas por separado; los ejercicios sin duración reducen la cobertura. Estas métricas llevan `source=manual_execution_log`, unidad, cobertura y base de cálculo. `plan_adherence` continúa midiendo por separado sesiones planificadas marcadas como completadas; no infiere adherencia desde los registros manuales ni desde actividades coincidentes.

## Análisis y reportes disponibles

La comparación entre actividades y la curva de potencia están disponibles localmente y se describen en [comparación y curva de potencia](activity-comparison.md). Los reportes semanales, mensuales y personalizados guardan snapshots inmutables y exportan JSON/CSV con cobertura y procedencia; véase [reportes](reports.md). Estas operaciones usan datos cacheados y no consultan Garmin al calcularlos.

El resumen no calcula zonas, CTL/ATL/TSB, deriva cardíaca, VAM, mejores esfuerzos de running ni progresión de fuerza ejecutada. No se calculan valores a partir de sensores inexistentes. La recuperación disponible se limita a los datos de sueño que Garmin devuelve y que ya están cacheados; otros indicadores de salud/entrenamiento no están integrados aún.

Si una disciplina no tiene actividades en el período, se informa cero actividades y cobertura cero; sus métricas sin muestra permanecen `null`. Los métodos y límites del reporte se documentan en [reports.md](reports.md).
