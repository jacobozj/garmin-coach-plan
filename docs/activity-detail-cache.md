# Caché del detalle de actividad

`GET /api/activities/{id}` lee únicamente SQLite. Conserva el resumen y sus cuatro métricas actuales, y añade dentro de `activity`:

- `detail_status`: `unloaded`, `loaded` o `empty`.
- `detail_loaded_at`: hora UTC de la primera lectura, o `null`.
- `detail`: objeto plano curado, o `null` si no se ha consultado o Garmin no encontró la actividad.

`POST /api/activities/{id}/detail-sync` solicita `get_activity` al MCP local solo cuando aún no hay un resultado guardado. Devuelve la misma forma que `GET`. Una segunda solicitud, incluso tras reiniciar la API, usa el resultado cacheado. Una lectura fallida devuelve HTTP 503 y deja `detail_status=unloaded` para permitir el reintento. Una actividad no incluida en el histórico local devuelve HTTP 404 y no se consulta en Garmin. Una ausencia confirmada por Garmin se guarda como `empty`.

El detalle usa únicamente los campos escalares curados por `Taxuspt/garmin_mcp` en el SHA `a2ca5fcac34524b83814fe2fcf3d479f8a75983f`: identificación, nombre, descripción, tipo, tiempos, distancia, velocidad, pulso, calorías, cadencia, potencia, efectos y carga de entrenamiento, elevación, intensidad, laps y fabricante del dispositivo. Los nombres y unidades son los del contrato MCP (`*_seconds`, `*_meters`, `*_mps`, `*_bpm`, `*_watts`, etc.); las claves ausentes se omiten. No se almacenan rutas, coordenadas ni respuestas MCP completas. La base local sí puede contener descripción y métricas de salud: mantenerla privada y excluirla de commits y logs.

La migración `0006` agrega `activities.detail_json` y `activities.detail_loaded_at`, ambos anulables. Las filas existentes empiezan en `unloaded`; la sincronización del resumen no borra el detalle. Antes de actualizar una instalación con datos reales, respaldar el archivo SQLite; ejecutar `python -m alembic upgrade head`. Para revertir el esquema: `python -m alembic downgrade 0005`; esto elimina todos los detalles cacheados, pero conserva las actividades y sus resúmenes. La API debe estar detenida durante migración o reversión.

El bloqueo de solicitudes simultáneas cubre una instancia del proceso API. Si se ejecutan varias instancias sobre la misma base, pueden ocurrir dos lecturas Garmin concurrentes; la operación es de solo lectura y ambas convergen en una fila de caché.
