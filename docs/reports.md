# Reportes locales

La API crea reportes desde las actividades cacheadas, métricas de recuperación, sesiones planificadas y ejecuciones manuales de fuerza/movilidad. Las ejecuciones manuales aparecen como métricas separadas de las actividades y los planes; solo se agregan valores de carga/repeticiones y duraciones efectivamente registrados. Generar o exportar un reporte no llama a Garmin. Los snapshots son append-only en la API: guardan el JSON calculado y no se recalculan al leerlos.

## Periodos y zona horaria

- `week`: semana ISO de lunes a domingo para `reference_date`.
- `month`: mes calendario completo, incluido el 29 de febrero en años bisiestos.
- `custom`: `start_date` y `end_date` inclusivos, hasta 366 días.

Las fechas son fechas locales sin conversión de instante. El snapshot guarda la zona efectiva `APP_TIMEZONE` (por defecto `America/Bogota`), que también determina `Activity.local_date` durante la sincronización. El timezone editable del perfil no reinterpreta fechas históricas.

## API

La página `/reports` permite escoger el periodo y filtrar disciplina, revisar cobertura/fuente/datos ausentes, guardar el snapshot y descargar sus exportaciones.

- `GET /api/reports/preview?period_type=week&reference_date=2026-12-02`
- `GET /api/reports/preview?period_type=month&reference_date=2026-12-02`
- `GET /api/reports/preview?period_type=custom&start_date=2026-12-01&end_date=2026-12-14`
- `POST /api/reports/snapshots?...` guarda el mismo cálculo en una fila nueva.
- `GET /api/reports/snapshots` lista snapshots de la cuenta activa.
- `GET /api/reports/snapshots/{id}` lee un snapshot; `GET .../export?format=json|csv` lo descarga.

JSON incluye `schema_version`, `calculation_version`, fecha UTC de generación, periodo, zona, fuentes y watermarks de las últimas sincronizaciones exitosas. Las ejecuciones usan `source=manual_execution_log`; tonelaje (`kg_repetitions`) solo cuenta series con carga y repeticiones conocidas, y movilidad expone sesiones, ejercicios y duración como métricas distintas. CSV aplana también estas métricas e incluye periodo, sección, disciplina, valor/unidad, numerador, denominador, cobertura, fuente y base de cálculo. No se exportan nombres, IDs de actividades ni rutas.

La suma de duración/distancia y el ritmo derivado de duración registrada conservan la cobertura y fuente de #46. Recuperación reporta promedio de valores diarios disponibles; cobertura es días disponibles sobre días calendario. Los valores ausentes permanecen `null`, nunca se convierten a cero. Las métricas de ejecución manual se calculan directamente de los registros locales y quedan congeladas dentro del snapshot; actualizar el registro después de guardar no modifica exportaciones existentes.

La comparación de #47 se ejecuta localmente con `compare_activities` sobre ventanas solapadas de hasta cuatro actividades por disciplina. Los solapamientos se deduplican por ID solo durante el cálculo; snapshots y exportaciones guardan mediana por actividad, numerador/denominador, cobertura, fuente y base, sin ID ni nombre. La curva de potencia aplica `power_duration_curve` a cada caché del periodo y toma por duración el mayor máximo promedio individual. No calcula el promedio de curvas. Cada punto incluye actividades contribuyentes/elegibles, cobertura, procedencia FIT y campo seleccionado (`fit_standard`, `connect_iq` o ambos), método y base; si ninguna actividad tiene una ventana válida, su valor es `null`. Para esta cobertura, las elegibles son todas las actividades en caché de esa disciplina en el periodo, incluso si no tienen potencia registrada.

## Migración y pruebas

Aplicar migraciones con `alembic upgrade head` antes de usar el endpoint de snapshots. Las pruebas usan SQLite temporal y datos sintéticos; no leen la base local ni usan credenciales Garmin.
