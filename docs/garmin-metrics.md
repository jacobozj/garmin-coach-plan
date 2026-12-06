# Métricas Garmin locales

La sección de métricas de salud y entrenamiento usa el gateway MCP fijado a `a2ca5fcac34524b83814fe2fcf3d479f8a75983f`. El contrato de herramientas y argumentos revisado mediante `initialize`/`tools/list` está en [contracts/garmin_read_tools.json](contracts/garmin_read_tools.json). No se sincroniza automáticamente al arrancar: inicia la lectura en el panel **Métricas Garmin**. Las llamadas son solo de lectura y sus resultados se guardan en SQLite; no se almacenan identificadores de dispositivo, FIT crudo ni series de sensores.

## Operaciones y límites verificados

| Herramienta | Uso en la aplicación | Límite/forma upstream |
|---|---|---|
| `get_stats(date)` | Pasos, distancia, calorías, minutos activos, pulso mínimo/máximo/reposo, estrés, Body Battery, SpO₂ y respiración del día | Un día por llamada; campos opcionales según cuenta, dispositivo y sensor |
| `get_training_readiness(date)` | Último snapshot del día: score, recuperación, carga aguda, HRV y factores disponibles | Puede devolver lista vacía o faltar; no se inventan valores |
| `get_training_status(date)` | Estado, feedback, cargas, relación de carga y VO₂ actual cuando estén presentes | Snapshot del dispositivo/fecha; puede no tener observación histórica para todos los días |
| `get_training_load_balance(date)` | Carga aeróbica baja/alta y anaeróbica frente a rangos objetivo | Snapshot opcional; cada banda/factor puede faltar |
| `get_hrv_trend(start_date,end_date)` | HRV nocturno, promedio semanal y estado | Rango máximo de 30 días |
| `get_training_load_trend(start_date,end_date)` | ATL, CTL, TSB y ratio disponible | Rango máximo de 90 días; la app limita el job conjunto a 30 días por HRV |
| `get_vo2max_trend(start_date,end_date)` | VO₂ máximo por modalidad, con indicación de valor arrastrado | Rango máximo de 90 días; Garmin puede devolver puntos no diarios |

Aunque `get_stats` pueda entregar `sleeping_seconds`, el snapshot lo omite para no duplicar el panel dedicado de sueño. La sincronización consulta primero las tres tendencias acotadas una vez por job y luego consulta secuencialmente stats, readiness, status y balance por día. El rango permitido por la app es inclusivo y máximo de 30 días. Si se interrumpe, conserva `next_date`; reintentar el mismo rango hace UPSERT por cuenta y fecha. Los fallos parciales dejan checkpoint para continuar. La cobertura indica muestras de cada campo sobre días calendario elegibles; un día con snapshot sin campos no cuenta como día con datos.

## Fuentes, unidades y reportes

Cada campo conserva `source` (`garmin_daily_stats`, `garmin_training_readiness`, `garmin_training_status`, `garmin_training_load_balance` o tendencia HRV/carga/VO₂). En demo, todos se etiquetan `synthetic_fixture`, también los campos anidados. Las unidades se guardan con el valor; ejemplos: metros, calorías, pasos, bpm, segundos, %, ms, ml/kg/min, horas y puntos de carga Garmin. Métricas Garmin no se mezclan con actividades completadas, sueño ni ejecuciones manuales.

Los reportes congelan los snapshots disponibles al crearse. Para el intervalo inclusivo, el CSV incluye `numerator`, `denominator`, `coverage`, `source` y `basis` por indicador. Las bases de agregación son:

- `sum_of_recorded_local_daily_values`: pasos, distancia, calorías y minutos aditivos.
- `mean_of_recorded_local_daily_values`: medidas diarias y scores observados, por ejemplo estrés, pulso, Body Battery cargado/descargado, SpO₂, HRV y factores porcentuales. Se promedian solo días con muestra; la cobertura deja visible el denominador completo.
- `latest_non_missing_garmin_snapshot`: estados/etiquetas, Body Battery actual, readiness actual, tiempo de recuperación, VO₂, y estado/carga/ratio de entrenamiento que representan una condición o snapshot, no un total del período.

No hay lecturas reales verificadas para estas operaciones todavía. La disponibilidad depende del dispositivo, sensores, historial y cuenta, y la API no presenta estas métricas como evaluación médica.
