# Primer resumen analítico

`GET /api/analytics/summary` agrega los registros locales de actividades para las disciplinas cuya etiqueta de deporte está reconocida. Se puede indicar el período inclusivamente con `from_date` y `to_date`; deben enviarse ambas o ninguna. Sin fechas, se usa una ventana de 28 días que termina en la última actividad sintética en demo o en la fecha local configurada en modo real.

La respuesta conserva las claves de deporte que ya usa la API (`road_biking`, `mountain_biking`, `running`, `strength_training`, `stretching`). Los alias Garmin `cycling`, `trail_running`, `treadmill_running`, `strength` y `mobility` se agregan en esas claves respectivas. Cada métrica incluye valor, unidad, cantidad de muestras válidas, actividades elegibles, cobertura y fuente. Un valor sin muestras es `null`, nunca cero inventado. Las sumas son resúmenes por actividad, no muestras de sensor.

El ritmo de running se deriva como duración registrada total dividida por distancia registrada total, en segundos por kilómetro. Es un promedio ponderado por distancia y **no representa ritmo en movimiento**; requiere duración y distancia positivas en la misma actividad. La API incluye `basis`, `source` y `interpretation` para hacer visible esa limitación.

La adherencia de movilidad compara sesiones planificadas locales marcadas `completed` con sesiones `planned` o `completed` del mismo período. La fuente es el estado marcado manualmente, no una inferencia basada en una actividad coincidente. Si no hay sesiones elegibles, el porcentaje es `null`.

La tabla `planned_exercises` representa ejercicios prescritos, no series ejecutadas. Por ello el volumen ejecutado de fuerza se devuelve como no disponible; el sistema no transforma el plan en una medición realizada. La actividad de fuerza sí puede aportar frecuencia y duración registradas.

Las disciplinas sin actividad durante el período aparecen con cero actividades, métricas `null` y cobertura de cero. No se calculan todavía zonas, potencia-duración, carga, comparaciones ni reportes guardados; se mantienen como siguientes entregables de fase 4.
