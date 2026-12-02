# Potencia FIT bajo demanda (issue #25)

La dependencia `Taxuspt/garmin_mcp` permanece fijada al SHA `a2ca5fcac34524b83814fe2fcf3d479f8a75983f`. `scripts/audit_upstream.py` volvió a capturar `tools/list` sin tokens y confirmó `get_activity_fit_messages(activity_id, message_types, include_records, message_offset, message_limit)`. El código upstream descarga el FIT original **en memoria** en cada llamada, lo analiza completo y pagina solo la respuesta; los campos `record` incluyen nombre, valor, unidad y número de definición cuando fitparse los conoce. Esto no garantiza que un campo Connect IQ esté presente ni que coincida con una edición posterior en Garmin Connect. No se hizo una lectura real de potencia para este cambio.

## Flujo y límites

En el detalle de ciclismo, `POST /api/activities/{id}/power-sync` solicita exclusivamente `message_types=["record"]` e `include_records=true`. La paginación usa 1000 mensajes por llamada, hasta 30 000 registros, FIT de 32 MiB y respuesta MCP de 6 millones de caracteres por página. Se comprueban ID, fuente, tamaño constante del FIT, cantidad total constante, orden de mensajes, cursor y final completo. Una respuesta inválida o interrumpida devuelve error reintentable; no guarda una serie parcial.

La tabla `activities` añade `power_json` y `power_loaded_at` con migración `0008`. Se persisten solo muestras curadas (`timestamp` UTC, `watts`, unidad, identificador del campo y origen), conteos, agregados y una huella del mapeo; la huella permite volver a consultar si cambia la configuración Connect IQ. No se guardan el archivo, mensaje FIT crudo, coordenadas, rutas ni campos desconocidos. `GET /api/activities/{id}/power` entrega un máximo de 300 muestras para la gráfica; la media, máxima y cobertura provienen de todas las muestras válidas de la caché. El endpoint de detalle solo entrega resumen y estado. Las actividades ajenas a ciclismo devuelven `unsupported`; FIT ausente o sin potencia identificada devuelve `empty`; antes de leer o tras cambiar el mapeo, `unloaded`. Una lectura fallida conserva `unloaded` para reintentar.

La cobertura es **muestras válidas / registros `record`**; no representa porcentaje de tiempo ni continuidad de esfuerzo. Intervalo mediano, frecuencia observada (inverso del intervalo mediano) y huecos se calculan con timestamps de muestras válidas. La media es aritmética de watts válidos, no ponderada por tiempo; la máxima es el máximo medido. Cero watts es válido. Se omiten valores negativos, no finitos, sin timestamp, con timestamp duplicado o sin unidad confirmada. No se interpola. La potencia normalizada queda sin calcular porque faltan garantías de continuidad y de muestreo uniforme. La gráfica muestra puntos, no una línea que sugiera datos entre muestras.

## Identificación de campos

El único campo estándar activo por defecto es el `record.power` del perfil FIT: número de definición 7 y unidad `watts`, comprobados en el perfil fitparse instalado. Un campo Connect IQ solo se acepta cuando se configura **exactamente** nombre, número y unidad mediante `GARMIN_CONNECT_IQ_POWER_FIELDS`, una lista JSON de hasta ocho objetos. Ejemplo de forma, no un mapeo real:

```json
[{"name":"nombre_confirmado","definition_number":42,"units":"watts"}]
```

El ejemplo demo `synthetic_ci_power`/42/`watts` es ficticio y se activa solo en modo demo. Antes de configurar un campo real se requiere una inspección autorizada de metadatos saneados del FIT de esa actividad; no copiar FIT ni valores personales a issues, logs o fixtures. Múltiples campos identificados en un mismo registro se consideran ambiguos y se excluyen. Los nombres y unidades reales de Connect IQ siguen sin verificarse.

## Operación y reversión

Antes de aplicar `0008` sobre `data/garmin_real.db`, detener la API y hacer una copia privada fuera del repositorio. `python -m apps.api.app.serve` aplica la migración al iniciar. Con la API detenida, `python -m alembic downgrade 0007` elimina solo la caché de potencia; conserva actividades, detalles y vueltas. El FIT original se vuelve a consultar únicamente al pulsar el botón después de esa reversión.
