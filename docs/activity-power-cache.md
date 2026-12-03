# Potencia FIT bajo demanda (issue #25)

La dependencia `Taxuspt/garmin_mcp` permanece fijada al SHA `a2ca5fcac34524b83814fe2fcf3d479f8a75983f`. La app inicia `apps.api.app.garmin.local_mcp_extension`, que importa el MCP fijado y amplía su registro de herramientas con `get_activity_power_fit`. El registro local ocurre después de que upstream configura el cliente Garmin, por lo que se reutiliza la misma sesión autenticada. No se copian ni modifican archivos upstream. Como el adaptador usa el hook `activity_analysis.register_tools`, todo cambio de SHA exige volver a comprobarlo y validar el contrato MCP.

## Flujo y límites

En el detalle de ciclismo, `POST /api/activities/{id}/power-sync` solicita páginas de 1000 registros a la herramienta local. La extensión pide el FIT original usando la sesión MCP activa y el cliente HTTP autenticado de `garminconnect==0.3.2`, en modo streaming. La descarga comprimida se limita a 16 MiB antes de acumularla. ZIP/gzip se expande en memoria con tope de 32 MiB y razón máxima 100:1; se rechazan ZIP con cero o varios FIT. El decoder tiene topes de 50 000 mensajes, 30 000 registros, 128 definiciones y 25 segundos; la descarga tiene un límite de 60 segundos y el JSON MCP, 6 millones de caracteres por página.

El SDK decodifica el FIT completo en memoria, pero los bytes crudos y los mensajes FIT no salen del proceso MCP. Entre páginas se conserva por hasta 90 segundos un único resultado acotado con timestamps, potencia estándar, muestras Connect IQ configuradas y metadatos; nunca se conservan coordenadas ni valores de campos no seleccionados. La API vuelve a validar identidad, tamaño, continuidad, cursor, campos, valores y unidades antes de persistir. Los límites de bytes y mensajes acotan el trabajo; el decoder no corre dentro de una cuota estricta del sistema operativo.

La tabla `activities` añade `power_json` y `power_loaded_at` con migración `0008`. Se persisten solo muestras curadas (`timestamp` UTC, `watts`, unidad, identificador del campo y origen), conteos, agregados y una huella del mapeo; la huella permite volver a consultar si cambia la configuración Connect IQ. No se guardan el archivo, mensaje FIT crudo, coordenadas, rutas ni campos desconocidos. `GET /api/activities/{id}/power` entrega un máximo de 300 muestras para la gráfica; la media, máxima y cobertura provienen de todas las muestras válidas de la caché. El endpoint de detalle solo entrega resumen y estado. Las actividades ajenas a ciclismo devuelven `unsupported`; FIT ausente o sin potencia identificada devuelve `empty`; antes de leer o tras cambiar el mapeo, `unloaded`. Una lectura fallida conserva `unloaded` para reintentar.

La cobertura es **muestras válidas / registros `record`**; no representa porcentaje de tiempo ni continuidad de esfuerzo. Intervalo mediano, frecuencia observada (inverso del intervalo mediano) y huecos se calculan con timestamps de muestras válidas. La media es aritmética de watts válidos, no ponderada por tiempo; la máxima es el máximo medido. Cero watts es válido. Se omiten valores negativos, no finitos, sin timestamp, con timestamp duplicado o sin unidad confirmada. No se interpola. La potencia normalizada queda sin calcular porque faltan garantías de continuidad y de muestreo uniforme. La gráfica muestra puntos, no una línea que sugiera datos entre muestras.

## Identificación de campos

El campo estándar activo es `record.power` del perfil FIT: número de definición 7 y unidad `watts`. Los campos Connect IQ se configuran opcionalmente en `GARMIN_CONNECT_IQ_POWER_FIELDS` por `application_id`, `developer_data_index`, `definition_number` y unidad. Ejemplo estructural con valores ficticios:

```json
[{"application_id":"00112233445566778899aabbccddeeff","developer_data_index":7,"definition_number":42,"units":"watts"}]
```

`garmin-fit-sdk==21.223.0` extrae `developer_data_id` y `field_description` del FIT original. La selección usa `(application_id, developer_data_index, field_definition_number)`; nombre y unidad describen el campo, no son su identidad. La escala y el offset FIT se aplican antes de validar watts. El endpoint de potencia devuelve los candidatos saneados para inspeccionarlos localmente. El mapeo real confirmado de CyclingDF4 2 se documenta a continuación sin datos de la actividad.

### CyclingDF4 2

Se validó una lectura real autorizada sin conservar el archivo ni datos de la actividad. El `application_id` extraído fue `40f6af01a3e94edfa936a2bdb5c37bc6`, que coincide con el identificador público de [CyclingDF4 2 en Connect IQ Store](https://apps.garmin.com/en-US/apps/40f6af01-a3e9-4edf-a936-a2bdb5c37bc6). El FIT describió `curPower` como `developer_data_index=0`, `field_definition_number=0`, unidad `W`; este campo produjo muestras válidas en los registros. `avgPower`, definición 1, también aparece en la descripción con unidad `W`, pero no produjo valores por registro en esa actividad. La configuración selecciona solo `curPower`; el valor validado ya está en `.env.example`. No se guardaron el nombre/fecha/ID de la actividad, cantidades, valores de potencia, FIT ni coordenadas.

## Operación y reversión

Antes de aplicar `0008` sobre `data/garmin_real.db`, detener la API y hacer una copia privada fuera del repositorio. `python -m apps.api.app.serve` aplica la migración al iniciar. Con la API detenida, `python -m alembic downgrade 0007` elimina solo la caché de potencia; conserva actividades, detalles y vueltas. El FIT original se vuelve a consultar únicamente al pulsar el botón después de esa reversión.
