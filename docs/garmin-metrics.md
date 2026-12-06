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

## Estimaciones locales para vívoactive 5 y otros dispositivos

El panel agrega dos estimaciones propias aunque Garmin no ofrezca las métricas comerciales correspondientes:

- **Señal de recuperación (0–100, heurística local):** promedio simple de hasta tres señales disponibles: puntuación de sueño Garmin; HRV nocturna comparada con la mediana personal de los 28 días anteriores; pulso en reposo comparado con esa mediana. Se requieren al menos dos señales actuales para mostrar un total. HRV y pulso requieren al menos 14 muestras en los 28 días previos. La señal HRV puntúa `100 + 200 × (actual / mediana − 1)`, limitada a 0–100; una HRV alta no supera 100. Pulso en reposo puntúa `100 − 5 × (actual − mediana)` por cada bpm de diferencia, limitado a 0–100. El sueño usa el score de Garmin tal cual. No es Training Readiness ni una recomendación de entrenar o descansar.
- **Carga cardiovascular (últimos 7 días):** TRIMP por bloques de Edwards: minutos en zonas de 50–60, 60–70, 70–80, 80–90 y 90–100% de FC máxima, ponderados 1–5. Requiere la FC máxima declarada en Perfil. Para cada actividad usa series FIT locales si cubren al menos la mitad de su duración; si no, puede asignar toda la actividad a la zona del pulso medio, señalando que es una aproximación más débil. Sin FC, duración o FC máxima, la actividad no suma; nunca se rellena con cero.

El cálculo de tiempo en zonas sigue el método de Edwards descrito en estudios de carga [1](https://pmc.ncbi.nlm.nih.gov/articles/PMC5468439/) y [2](https://cdn.clinicaltrials.gov/large-docs/08/NCT06466408/Prot_SAP_000.pdf#page=6). La señal de recuperación usa tendencias personales porque HRV y RHR varían individualmente; Garmin también advierte que HRV se afecta por entrenamiento, sueño, estrés, hábitos y otros factores y necesita tres semanas consistentes para su propio estado [manual del vívoactive 5](https://www8.garmin.com/manuals/webhelp/GUID-5D183A14-BB43-4A9B-B441-5F824214CE40/EN-US/GUID-9282196F-D969-404D-B678-F48A13D8D0CB.html). El promedio local y sus puntos son una heurística de producto sin validación clínica ni calibración contra Firstbeat.

No se calcula el cociente agudo/crónico ni se clasifica el riesgo de lesión: un estudio metodológico encontró que ACWR no añadió capacidad predictiva útil en su muestra y cuestionó los artefactos del ratio [3](https://doi.org/10.1007/s40279-020-01378-6). Garmin calcula Training Load mediante EPOC y su load focus por bandas aeróbicas/anaeróbicas; nuestros puntos de pulso no son comparables con esa carga Garmin [descripción de Garmin](https://support.garmin.com/en-SG/?faq=SEkNpdGyhR917js0qQL3Q6).

Las series FIT se obtienen bajo demanda desde el detalle de cada actividad; una actividad sin serie usa su pulso medio si existe. Para cargar más series, abre una actividad y solicita la serie cardíaca desde su detalle. Para el score de recuperación se necesitan al menos dos señales del día; HRV y pulso requieren sus referencias de 14 muestras, mientras que la señal de sueño aparece cuando el resumen de sueño está sincronizado.

La API devuelve estos cálculos bajo `estimates` junto con sus componentes, método, fecha, número de actividades y base usada. Se recalculan al consultar los datos locales; no crean snapshots, no llaman a Garmin y no cambian actividades. En modo demo, las estimaciones siguen sujetas a datos sintéticos disponibles.

## Fuentes, unidades y reportes

Cada campo conserva `source` (`garmin_daily_stats`, `garmin_training_readiness`, `garmin_training_status`, `garmin_training_load_balance` o tendencia HRV/carga/VO₂). En demo, todos se etiquetan `synthetic_fixture`, también los campos anidados. Las unidades se guardan con el valor; ejemplos: metros, calorías, pasos, bpm, segundos, %, ms, ml/kg/min, horas y puntos de carga Garmin. Métricas Garmin no se mezclan con actividades completadas, sueño ni ejecuciones manuales.

Los reportes congelan los snapshots disponibles al crearse. Para el intervalo inclusivo, el CSV incluye `numerator`, `denominator`, `coverage`, `source` y `basis` por indicador. Las bases de agregación son:

- `sum_of_recorded_local_daily_values`: pasos, distancia, calorías y minutos aditivos.
- `mean_of_recorded_local_daily_values`: medidas diarias y scores observados, por ejemplo estrés, pulso, Body Battery cargado/descargado, SpO₂, HRV y factores porcentuales. Se promedian solo días con muestra; la cobertura deja visible el denominador completo.
- `latest_non_missing_garmin_snapshot`: estados/etiquetas, Body Battery actual, readiness actual, tiempo de recuperación, VO₂, y estado/carga/ratio de entrenamiento que representan una condición o snapshot, no un total del período.

No hay lecturas reales verificadas para estas operaciones todavía. La disponibilidad depende del dispositivo, sensores, historial y cuenta, y la API no presenta estas métricas como evaluación médica.
