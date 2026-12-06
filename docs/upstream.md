# Dependencia Garmin MCP — auditoría de fase 0

**Origen:** [Taxuspt/garmin_mcp](https://github.com/Taxuspt/garmin_mcp)  
**SHA fijado:** `a2ca5fcac34524b83814fe2fcf3d479f8a75983f` (consultado 2026-11-30)  
**Licencia:** MIT (`LICENSE` upstream)  
**Runtime:** Python >=3.10; aplicación local con Python 3.12+.  
**Dependencias principales declaradas en ese SHA:** `garminconnect==0.3.2`, `mcp>=1.28.1,<2`, `fitparse>=1.2.0`, `requests==2.33.0`, `python-dotenv==1.2.2`.

El extra Python `[garmin]` instala ese commit directamente y el backend lo inicia como subproceso MCP por `stdio`. No se copia ni modifica el core. El servidor registra herramientas antes de que termine el login; `tools/list` puede funcionar sin sesión Garmin, pero una llamada real de lectura requiere autenticación. La allowlist de runtime añade siete lecturas de salud/entrenamiento (`get_stats`, `get_training_readiness`, `get_training_status`, `get_training_load_balance`, `get_hrv_trend`, `get_training_load_trend`, `get_vo2max_trend`) a las lecturas descritas en la matriz y las extensiones locales `get_activity_power_fit` y `get_activity_series_fit`. El snapshot exacto de esquemas revisados está en [garmin_read_tools.json](contracts/garmin_read_tools.json); la lista completa del servicio sigue sin exponerse.

## Matriz de capacidades comprobadas en código upstream

| Necesidad | Herramienta en el SHA | Estado en esta app |
|---|---|---|
| Listar actividades paginadas | `get_activities(start, limit)`; límite upstream 100 | Integrada y comprobada con cuenta autorizada. |
| Detalle de actividad | `get_activity` | Integrado bajo demanda con caché local de campos escalares; contrato probado con fixtures sintéticas, sin lectura real de detalle todavía. |
| Vueltas de actividad | `get_activity_splits` | Integrado bajo demanda con caché local acotada; contrato probado con fixtures sintéticas, sin lectura real de vueltas todavía. |
| Series temporales de actividad | Upstream `get_activity_fit_messages` devuelve campos ya decodificados, incluidos campos de ubicación; `get_activity_fit_data` es una respuesta curada orientada a ciclismo | La app añade `get_activity_power_fit` y `get_activity_series_fit` mediante una extensión local del registrar del SHA fijado. Reutiliza el cliente autenticado, limita descarga/decodificación y procesa bytes en memoria con `garmin-fit-sdk`; no modifica archivos upstream. La app consume únicamente la respuesta curada de series; no persiste FIT crudo ni coordenadas. `get_activity_fit_data` sigue fuera de allowlist. Ver [contrato y cobertura](activity-series-contract.md) y [caché de potencia](activity-power-cache.md). |
| Perfil y unidades | `get_user_profile`, `get_unit_system`, otras | Disponible upstream; aún no integrada. |
| Resumen de sueño diario | `get_sleep_summary(date)` | Integrado y comprobado con una lectura autorizada de una noche reciente; sin publicar valores personales. |
| Métricas de salud y entrenamiento | `get_stats(date)`, `get_training_readiness(date)`, `get_training_status(date)`, `get_training_load_balance(date)`, `get_hrv_trend(start_date,end_date)`, `get_training_load_trend(start_date,end_date)`, `get_vo2max_trend(start_date,end_date)` | Integradas en sincronización local de solo lectura. Contratos capturados con `tools/list`; no se hizo lectura real de estas métricas. Ver [métricas Garmin](garmin-metrics.md). |
| Descargar FIT/GPX/TCX | `download_activity_file` | Disponible upstream; no habilitada. Escribe archivo local. |
| Crear workout | `upload_workout` | Adaptador local opt-in; exige preview vigente y confirmación. No se ha hecho una escritura real de validación. |
| Agendar workout | `schedule_workout` | Adaptador local opt-in; verifica la entrada en calendario y permite reconciliar antes de reintentar. No se ha hecho una escritura real de validación. |
| Enviar a dispositivo | `push_workout_to_device` | Desactivado en la app: upstream no devuelve ID de solicitud y cada invocación encola otra copia. |
| Importar archivo de actividad completada | No hay `upload_activity` ni herramienta equivalente en el catálogo completo de 157 herramientas | No soportado. `create_manual_activity` solo registra datos resumidos manualmente; `upload_course` crea un curso de navegación desde GPX, no una actividad completada. La aplicación no ofrece endpoint ni UI de importación y no simula éxito. |

### Importación de actividades completadas (auditada; no soportada)

Se comprobó el SHA instalado `a2ca5fcac34524b83814fe2fcf3d479f8a75983f` (confirmado también por `direct_url.json` del paquete) mediante `initialize` y `tools/list` por `stdio`, sin credenciales y sin ejecutar herramientas. El catálogo completo contiene 157 herramientas; no incluye `upload_activity` ni una operación para enviar una grabación FIT, TCX o GPX como actividad completada.

Hay dos operaciones de escritura con nombres cercanos, pero con semántica distinta:

- `create_manual_activity` requiere `type_key`, `date` y `duration_minutes`; opcionalmente acepta `start_time`, `activity_name`, `distance_km` y `time_zone`. Su descripción indica que registra manualmente una actividad hecha sin reloj; no carga archivo, trazado, muestras de sensores ni datos FIT.
- `upload_course` requiere `gpx_path` y guarda ese GPX como un curso de navegación, opcionalmente con nombre, tipo y descripción. Un curso puede enviarse a un reloj para navegar; no es una actividad ya realizada.
- `download_activity_file` descarga FIT, GPX, TCX o CSV desde una actividad existente en Garmin; es exportación, no importación.

La app no expone estas escrituras upstream y no tiene ruta de importación completada; por tanto, la capacidad queda explícitamente no disponible y no se debe mostrar como exitosa. La comprobación fue solo de código y esquemas MCP, sin crear actividades, subir cursos ni modificar Garmin.

La matriz de capacidades se contrastó con el código del SHA fijado (`activity_management.py`, `activity_analysis.py`, `health_wellness.py`, `workouts.py`, `devices.py`, `tool_annotations.py` y `tool_profiles.py`). El contrato de lectura en runtime se capturó aparte con `initialize` y `tools/list` por stdio, restringido a una allowlist de nueve herramientas de solo lectura; sus esquemas están en [contracts/garmin_read_tools.json](contracts/garmin_read_tools.json). Para verificar ausencia de importación se usó el catálogo completo, según la auditoría anterior. El comando reproducible del snapshot de lectura es `python scripts/audit_upstream.py` en un entorno con ese SHA upstream instalado. La lectura real paginada de actividades se comprobó con una cuenta autorizada; no se registran datos personales de esa prueba en el repositorio.

### Contrato de escritura de workout (auditado y opt-in)

En ese SHA, [`upload_workout` en `src/garmin_mcp/workouts.py`](https://github.com/Taxuspt/garmin_mcp/blob/a2ca5fcac34524b83814fe2fcf3d479f8a75983f/src/garmin_mcp/workouts.py) registra un argumento requerido `workout_data` de tipo objeto genérico; MCP no publica un esquema de campos anidado ni un esquema de salida. El código upstream espera DTO Garmin: `ExecutableStepDTO` y `RepeatGroupDTO`, árbol `workoutSegments[].workoutSteps`, IDs/keys coincidentes para disciplina, pasos, condición de finalización y objetivo. El contador `stepOrder` es global en recorrido depth-first; los repeats requieren condición `iterations` (ID 7) y número de iteraciones. Los objetivos tienen restricciones contextuales: por ejemplo, `heart.rate.zone` usa zona 1–5, porcentajes de potencia ciclista usan `power.zone` (ID 2) y rangos absolutos usan `power.between` (ID 6). Running (ID 1), cycling (ID 2), strength_training (ID 5) y mobility (ID 11) aparecen en la referencia upstream de `workout_templates.py`; fuerza necesita categoría y nombre de ejercicio por paso.

La respuesta exitosa se cura como texto JSON con `status: success` y `workout_id` cuando Garmin devuelve ID; los errores se devuelven como texto `Error uploading workout: ...`, sin un esquema MCP de salida. La API local genera un DTO de preview (sin invocar MCP) para running, cycling (ruta/MTB), mobility y strength con `category`, `exercise_name` y fin por repeticiones; pasos regulares/repeat; tiempos/distancias; FC absoluta/zona nombrada, potencia ciclista absoluta o porcentaje FTP y ritmo de running. Cadencia y zonas no nombradas `Z1`–`Z5` se bloquean. Duración solo suma tiempos explícitos; metros, repeticiones y pasos abiertos no estiman tiempo. El mapper de ejercicios no valida exhaustivamente los enums frente a Garmin Connect. Los contratos sintéticos cubren árbol repeat, repeticiones y campos de objetivo, pero el DTO no se ha enviado a Garmin y no prueba aceptación en Connect. No se llamó a `upload_workout`; toda escritura sigue deshabilitada.

Los esquemas MCP de las operaciones de publicación se capturan con `python scripts/audit_workout_publication_contract.py`; el script aísla tokens y solo ejecuta `initialize` y `tools/list`, nunca invoca estas herramientas. El snapshot está en [contracts/garmin_publication_tools.json](contracts/garmin_publication_tools.json). En el SHA fijado, `upload_workout(workout_data)` y `schedule_workout(workout_id, calendar_date)` devuelven texto JSON dentro de un bloque MCP; la creación devuelve `workout_id`, mientras que la agenda solo confirma `workout_id` y fecha. `get_scheduled_workouts(start_date, end_date)` permite buscar la entrada de calendario y su `scheduled_workout_id`; `schedule_workout` también comprueba si ya existe antes de agendar y documenta la operación como idempotente.

`push_workout_to_device(workout_id, device_id?)` confirma que puso el workout en cola de Garmin Connect, no que llegó físicamente al reloj. No entrega un ID de solicitud y cada llamada crea otra entrada; por eso un timeout no se puede reintentar a ciegas. Programar el workout en el calendario no requiere este envío separado. La aplicación no habilita este paso hasta disponer de reconciliación verificable.

El adaptador real se habilita solo en entorno local con `GARMIN_MODE=real` y `GARMIN_WORKOUT_WRITES_ENABLED=true`; cualquier otra combinación falla al iniciar. La configuración predeterminada usa el gateway sintético. En modo real, el endpoint conserva la validación del hash/revisión del preview y el checkbox de confirmación, persiste la operación antes de llamar a MCP y reporta `external_effect=true`. La creación se reconcilia comparando el DTO enviado con la lectura `get_workout_by_id(raw=true)`; si un timeout deja el resultado ambiguo y no se encuentra una coincidencia exacta, la operación queda `unknown` y no vuelve a crear. La agenda se consulta por fecha e ID de workout antes de reintentar; la herramienta upstream también comprueba duplicados.

Para habilitarlo manualmente en `.env`, usar `GARMIN_MODE=real`, `APP_ENV=local` y `GARMIN_WORKOUT_WRITES_ENABLED=true`, autenticar Garmin mediante el flujo interactivo normal y reiniciar la API para cargar la sesión. La app no envía un workout por sí sola: se debe abrir el preview y confirmar el nombre y, si aplica, la fecha de agenda. CI y pruebas locales usan gateway sintético/falso. Una prueba manual real autorizada confirmó la creación, la reconciliación ante redondeo numérico de Garmin y la aparición del workout en el calendario; no se guardaron en este repositorio datos personales de la sesión. Por tanto, el flujo de creación y agenda quedó validado manualmente para esa prueba, sin afirmar compatibilidad universal con todos los DTO, deportes o dispositivos.

El gateway local de actividades se probó por `stdio`: `initialize` y `tools/list` devolvieron seis herramientas sin tokens Garmin. También se verificó una sincronización real exitosa de actividades. La nueva auditoría de sueño devolvió siete esquemas con tokens aislados y sin llamar a Garmin. No se ejecutaron escrituras.

### Contrato de `get_sleep_summary`

En el SHA fijado, `tools/list` exige un argumento `date` de tipo string. La descripción upstream indica formato `YYYY-MM-DD`, pero el esquema no lo valida; la aplicación debe validar esa fecha antes de llamar. La herramienta consulta una sola noche y devuelve un bloque de texto JSON con claves **opcionales** como `sleep_seconds` (segundos), `sleep_score`, `deep_sleep_seconds`, `rem_sleep_seconds` y `resting_heart_rate_bpm`. No incluye la fecha solicitada en el JSON; el adaptador debe conservarla. Si no hay sueño devuelve texto `No sleep summary found for YYYY-MM-DD`; los fallos pueden llegar como texto `Error retrieving sleep summary: ...` incluso sin `isError=true`. Un JSON `{}` tampoco prueba que haya sueño medido. El código upstream omite campos `None`; no se deben rellenar con cero.

Una lectura real de `get_sleep_summary` por `stdio` en el SHA fijado devolvió un objeto JSON con campos opcionales; se verificaron solo los nombres de campos, sin guardar ni imprimir sus valores. Esto confirma el transporte y el formato de una noche, no la cobertura histórica ni la disponibilidad de sensores en otras fechas.

### Contrato de `get_activity`

El esquema registrado en `tools/list` exige un único argumento `activity_id`, de tipo entero o string. El código upstream convierte el argumento con `int(activity_id)` antes de consultar Garmin: un string no numérico pasa la validación del esquema, pero termina en el error de texto descrito abajo. La respuesta exitosa es **un bloque de texto que contiene un objeto JSON**, no un objeto MCP tipado. No hay esquema de salida registrado.

La herramienta construye un resumen a partir de `activityId`, `activityName`, `description`, `activityTypeDTO`, `eventTypeDTO`, `summaryDTO` y `metadataDTO`. Estos son los nombres que puede emitir; elimina cada clave cuyo valor sea `None`:

| Grupo | Campos de salida | Etiquetas de unidad en upstream |
|---|---|---|
| Identidad | `id`, `name`, `description`, `type`, `event_type`, `parent_type` | `type` y `event_type` son claves Garmin; `event_type` puede faltar. |
| Tiempo | `start_time_local`, `start_time_gmt`, `duration_seconds`, `moving_duration_seconds`, `elapsed_duration_seconds` | Tiempo en segundos; las horas son strings Garmin, sin zona explícita. |
| Distancia y velocidad | `distance_meters`, `avg_speed_mps`, `max_speed_mps` | Metros y metros por segundo. |
| Pulso y energía | `avg_hr_bpm`, `max_hr_bpm`, `min_hr_bpm`, `calories`, `bmr_calories` | Pulsaciones por minuto y calorías. |
| Carrera | `avg_cadence`, `max_cadence`, `avg_stride_length_cm`, `avg_ground_contact_time_ms`, `avg_vertical_oscillation_cm`, `steps` | Cadencia y pasos según Garmin; centímetros y milisegundos donde indica el nombre. |
| Potencia | `avg_power_watts`, `max_power_watts`, `normalized_power_watts` | Vatios. |
| Efecto | `training_effect`, `anaerobic_training_effect`, `training_effect_label`, `training_load`, `moderate_intensity_minutes`, `vigorous_intensity_minutes` | Minutos donde indica el nombre; otras escalas son valores Garmin. |
| Elevación | `elevation_gain_meters`, `elevation_loss_meters`, `max_elevation_meters`, `min_elevation_meters` | Metros. |
| Recuperación y percepción | `recovery_hr_bpm`, `body_battery_impact`, `workout_feel`, `workout_rpe` | Valores Garmin; no inferir su escala ni significado si falta el dato. |
| Metadatos | `lap_count`, `has_splits`, `device_manufacturer` | `has_splits` indica existencia, no incluye los splits. |

Si Garmin no devuelve una actividad, upstream responde con texto `No activity found with ID {id}`. Cualquier excepción, incluso un ID inválido o un fallo de autenticación, se convierte en texto `Error retrieving activity: {detalle}`. Como en otras herramientas de este SHA, el adaptador debe reconocer estos textos aunque MCP indique `isError=false`, no exponer el detalle original y distinguirlos de un JSON correcto. Un objeto JSON vacío o sin `id` no garantiza identidad: validar el ID solicitado antes de guardarlo.

El resultado curado no contiene ruta, coordenadas, vueltas ni series temporales. `has_splits` no equivale a recibir los splits; la aplicación integra `get_activity_splits` como una lectura y caché separadas. No se verificó todavía una lectura real de detalle o vueltas con la cuenta; los campos y las unidades anteriores proceden del código fijado y pueden faltar según disciplina, dispositivo y sensores. Las fixtures de detalle y vueltas son sintéticas y no contienen ubicación.

El código copia valores de Garmin sin conversión ni comprobación de escala. Los sufijos de unidad describen el contrato publicado por upstream, pero aún no validan cada valor frente a una actividad real.

Las herramientas adicionales para series y recorrido, junto con sus límites de paginación y privacidad, están auditadas en [activity-series-contract.md](activity-series-contract.md). `get_activity_splits`, `get_activity_fit_messages` y las extensiones locales `get_activity_power_fit`/`get_activity_series_fit` son lecturas habilitadas. La aplicación no usa la respuesta genérica de `get_activity_fit_messages` para persistir series; usa la extensión local curada para excluir ubicación y limitar memoria. La descarga a disco sigue deshabilitada.

`get_activities` en este SHA devuelve algunos fallos como texto (`Error retrieving activities: ...`) aunque MCP marque `isError=false`. El adaptador clasifica mensajes de autenticación, límite de solicitudes y fallos transitorios sin devolver el texto original a la API. Este contrato no incluye `Retry-After` estructurado; la sincronización usa esperas locales para reintentar y conserva el checkpoint si los intentos se agotan.

## Actualización

El procedimiento reproducible de actualización y rollback está en el [runbook operativo](operations-runbook.md#actualizar-el-contrato-de-garmin-mcp). Mantener el SHA anterior/nuevo y comparar los contratos capturados antes de proponer una integración; no ejecutar escrituras reales durante esa comprobación.
