# Métricas analíticas locales

`GET /api/analytics/summary` agrega la caché local en un período inclusivo. Envía `from_date` y `to_date` juntas o ninguna. Sin fechas, usa los 28 días que terminan en la actividad sintética más reciente en demo o en la fecha local configurada en modo real. La respuesta identifica modo, fuente y zona horaria.

Las claves de disciplina son `road_biking`, `mountain_biking`, `running`, `strength_training` y `stretching`; alias Garmin como `cycling`, `trail_running`, `treadmill_running`, `strength` y `mobility` se agregan a esas claves. Las métricas de duración y distancia incluyen valor, unidad, actividades con muestra válida, actividades elegibles, cobertura y fuente. Los valores sin muestra son `null`; la suma opera sobre resúmenes por actividad, no sobre registros de sensor.

Para running, `recorded_duration_pace_seconds_per_km` divide la duración total registrada por la distancia total registrada de actividades que tienen ambos valores positivos. Es un promedio ponderado por distancia y no representa ritmo en movimiento. La respuesta incluye `basis`, `source` e `interpretation`.

Las ejecuciones reales de fuerza y movilidad ya se guardan por separado de `planned_exercises`; la página `/executions` y `POST /api/executions` permiten registrarlas y corregirlas localmente. Sin embargo, `GET /api/analytics/summary` todavía informa `executed_set_volume` como no disponible (`source=not_collected`) y no agrega repeticiones, carga o duración desde esos registros. La integración de esas métricas en el resumen y los reportes está pendiente en [issue #77](https://github.com/jacobozj/garmin-coach-plan/issues/77). Para movilidad, `plan_adherence` sigue comparando sesiones del plan marcadas manualmente como completadas con las elegibles; no infiere adherencia por una actividad coincidente. Sin sesiones elegibles, el porcentaje es `null`.

## Análisis y reportes disponibles

La comparación entre actividades y la curva de potencia están disponibles localmente y se describen en [comparación y curva de potencia](activity-comparison.md). Los reportes semanales, mensuales y personalizados guardan snapshots inmutables y exportan JSON/CSV con cobertura y procedencia; véase [reportes](reports.md). Estas operaciones usan datos cacheados y no consultan Garmin al calcularlos.

El resumen no calcula zonas, CTL/ATL/TSB, deriva cardíaca, VAM, mejores esfuerzos de running ni progresión de fuerza ejecutada. No se calculan valores a partir de sensores inexistentes. La recuperación disponible se limita a los datos de sueño que Garmin devuelve y que ya están cacheados; otros indicadores de salud/entrenamiento no están integrados aún.

Si una disciplina no tiene actividades en el período, se informa cero actividades y cobertura cero; sus métricas sin muestra permanecen `null`. Los métodos y límites del reporte se documentan en [reports.md](reports.md).
