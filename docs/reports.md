# Reportes locales

La API crea reportes exclusivamente desde las actividades, métricas de recuperación y sesiones planificadas que ya están en la base local. Generar o exportar un reporte no llama a Garmin. Los snapshots son append-only en la API: guardan el JSON calculado y no se recalculan al leerlos.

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

JSON incluye `schema_version`, `calculation_version`, fecha UTC de generación, periodo, zona, fuentes y watermarks de las últimas sincronizaciones exitosas. CSV aplana las métricas y lleva periodo, sección, disciplina, valor/unidad, numerador, denominador, cobertura, fuente y base de cálculo. No se exportan nombres, IDs de actividades ni rutas.

La suma de duración/distancia y el ritmo derivado de duración registrada conservan la cobertura y fuente de #46. Recuperación reporta promedio de valores diarios disponibles; cobertura es días disponibles sobre días calendario. Los valores ausentes permanecen `null`, nunca se convierten a cero. Fuerza ejecutada sigue no disponible si faltan ejecuciones almacenadas. El bloque de comparación marca explícitamente que #47 aún no está integrado; `build_report` acepta un proveedor puro para conectarlo sin fetch de Garmin una vez fijado su contrato. El paso de integración debe consumir el resultado de `POST /api/analytics/compare` en el periodo y preservar sus coberturas/procedencia; curvas por actividad solo se añadirán al reporte si el contrato #47 define cómo agregarlas al nivel de periodo (no se promedian curvas implícitamente).

## Migración y pruebas

Aplicar migraciones con `alembic upgrade head` antes de usar el endpoint de snapshots. Las pruebas usan SQLite temporal y datos sintéticos; no leen la base local ni usan credenciales Garmin.
