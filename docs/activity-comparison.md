# Comparación de actividades y curva de potencia

La ruta `/activities/compare` envía los IDs seleccionados a `POST /api/analytics/compare`. El backend lee únicamente las actividades de la cuenta local activa; no consulta Garmin ni modifica la caché. Acepta de dos a cuatro actividades de un grupo compatible: ciclismo de ruta, MTB, running, fuerza o movilidad. Alias como `cycling`/`road_biking` se agrupan como ruta; MTB se mantiene separado.

La respuesta lista la ventana temporal observada, duración y diferencia entre sesiones, y una tabla de campos con valor, unidad, cobertura y fuente por actividad. La duración y distancia salen del resumen de actividad; las demás métricas se toman del detalle cacheado o del resumen cuando existan. Un campo opcional cuyo detalle no se cargó aparece como ausente; la comparación no pide ese detalle a Garmin ni normaliza los totales por duración. Frecuencia cardiaca, potencia y carga mantienen sus campos originales; no se convierten en puntuaciones comparables.

La página de detalle incluye una curva potencia-duración solo cuando la serie de potencia ciclista ya está cargada. `GET /api/activities/{activity_id}/power` agrega los mejores promedios temporales para ventanas de 1, 5, 15, 30, 60, 300, 600 y 1200 segundos a partir de `power_json.samples`. No se descarga FIT ni se vuelve a llamar al MCP.

Metodología de la curva:

- Solo acepta timestamps ISO válidos, vatios finitos no negativos, unidad `W`/`watts` y fuente `fit_standard` o `connect_iq`.
- Selecciona una fuente para toda la curva: usa `fit_standard` si hay muestras válidas de esa fuente; Connect IQ se usa solo cuando no existe ninguna muestra estándar. Las muestras de la fuente no elegida se excluyen y se cuentan en `excluded_source_sample_count`; la cobertura usa las muestras únicas de la fuente elegida sobre el total de registros FIT.
- Si dos muestras válidas comparten timestamp, excluye todo el grupo duplicado en vez de escoger un valor arbitrario. Cuenta por separado muestras mal formadas y duplicados.
- Ordena por tiempo UTC y calcula intervalos a partir de las muestras únicas. Divide la serie cuando un intervalo supera dos veces la mediana inferior de los intervalos observados; ninguna ventana cruza ese hueco.
- Integra temporalmente las muestras dentro de intervalos contiguos para encontrar el mejor promedio exacto por duración. No estima valores dentro de los huecos ni interpola una serie a una frecuencia fija.
- `coverage_percent` es el número de timestamps válidos únicos de la fuente elegida dividido por los registros FIT declarados. `qualifying_windows` cuenta las ventanas completas disponibles por duración; si es cero, el promedio queda `null`.

El caché limita las muestras y elimina coordenadas y campos FIT no seleccionados antes de persistir. La curva no añade muestras crudas, rutas, identificadores Connect IQ ni FIT original a su respuesta. El campo `source` identifica procedencia (`synthetic_fixture` en demo o `garmin_fit_original` en modo real); `selected_field_source` indica si la curva tomó potencia estándar o el fallback Connect IQ. Una curva solo describe las muestras disponibles de esa actividad; no implica cobertura universal ni refleja necesariamente ediciones posteriores en Garmin Connect.

Verificación: `python -m pytest apps/api/tests/test_activity_analytics.py apps/api/tests/test_activity_power.py -q`; `npm run typecheck`; `npm run build`. Las fixtures son sintéticas.
