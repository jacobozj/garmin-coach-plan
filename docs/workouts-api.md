# Workouts locales: edición y preview

Los workouts son definiciones estructuradas locales, separadas de actividades realizadas, sesiones del calendario y workouts publicados. Todas las rutas están limitadas a la cuenta local activa. `source` es `manual`; CRUD, revisiones y preview no llaman al GarminGateway ni producen efectos externos. Una sesión planificada puede vincular un workout local de la misma cuenta y disciplina; la eliminación del workout desvincula las sesiones y conserva su historial.

La interfaz ofrece plantillas locales iniciales para ruta, MTB, running, fuerza y movilidad. Elegir una crea una copia editable en la biblioteca; no se sincroniza ni publica la plantilla fuente. Los bloques y objetivos siguen las mismas reglas de validación y preview que cualquier workout creado manualmente.

El editor visual permite cambiar la disciplina y el nombre; añadir, quitar, reordenar y editar pasos anidados; ajustar unidades, objetivos, notas, ejercicios de fuerza y bloques repetidos. Un paso nuevo no recibe duración inventada: hay que completarla antes de guardar. El preview muestra la última revisión guardada y se recalcula al guardar los cambios.

La publicación usa `GET /api/publication-mode` para distinguir la simulación local de una escritura Garmin habilitada. El modo real está apagado por defecto y solo se activa con `GARMIN_MODE=real`, `APP_ENV=local` y `GARMIN_WORKOUT_WRITES_ENABLED=true`. El endpoint de publicación requiere revisión, hash de preview vigente y `confirm=true`; la UI presenta el mismo resumen y solicita confirmación. Las escrituras automatizadas no usan cuenta Garmin: las pruebas inyectan un gateway falso o el simulador.

En modo real se crean workouts y, opcionalmente, se agendan en Garmin Connect. Se verifica la creación leyendo el DTO y la agenda consultando la fecha; los resultados ambiguos quedan `unknown` y no se duplican automáticamente. El envío directo a un reloj no está disponible porque el MCP fijado no ofrece ID de solicitud para reconciliarlo con seguridad. Habilitar la variable de entorno no ejecuta nada hasta que una persona confirme la operación en `/workouts`.

## API

- `GET /api/workouts`: lista definiciones locales.
- `POST /api/workouts`: crea un workout con `name`, `sport` y lista `steps`.
- `GET /api/workouts/{id}`: devuelve una definición.
- `PUT /api/workouts/{id}`: reemplaza la definición completa e incrementa la revisión.
- `DELETE /api/workouts/{id}`: elimina la definición y su historial local.
- `GET /api/workouts/{id}/revisions`: devuelve snapshots anteriores.
- `GET /api/workouts/{id}/preview`: valida localmente la definición y las bases disponibles para sus objetivos.
- `POST /api/workouts/{id}/publish`: en modo demo solamente, crea una operación sintética tras confirmar revisión y hash exactos del preview; acepta fecha opcional y destino sintético opcional.
- `GET /api/publications/{operation_id}`: lee estado e IDs sintéticos por paso.
- `POST /api/publications/{operation_id}/retry`: reconcilia cada paso pendiente/incierto y continúa desde el primero incompleto.

Disciplinas válidas: `road_cycling`, `mountain_biking`, `running`, `strength`, `mobility`. Los tipos de paso hoja son `warmup`, `interval`, `recovery`, `cooldown` y `open`; `repeat` contiene `repeat_count` y pasos anidados. La duración usa pareja explícita `duration_type` (`seconds` o `meters`) y `duration_value`. Pasos `open` pueden omitir duración si incluyen objetivo o nota.

Objetivos admitidos: valores absolutos `power_watts`, `heart_rate_bpm`, `pace_seconds_per_km`, `cadence_rpm`; relativos `power_percent_ftp`; o `heart_rate_zone` con `zone_name`. Todos requieren límites `minimum` y `maximum`. La vista previa señala objetivos FTP si el perfil no declara FTP, y zonas si no existe la zona declarada para esa disciplina. No convierte zonas, no calcula zonas ni inventa umbrales. Otros objetivos absolutos permanecen tal como fueron expresados.

La respuesta preview incluye `valid`, `issues` con la ruta concreta del paso y el objetivo que requiere datos, `known_duration_seconds`, `duration_complete`, `flags`, `garmin_translation` y `garmin_dto_preview`. La duración conocida suma solo los segundos explícitos, incluyendo multiplicadores de bloques `repeat`; distancias y pasos abiertos se señalan sin estimar tiempo. El DTO se construye localmente para disciplinas, pasos y objetivos auditados; incompatibilidades y bases faltantes bloquean la traducción y devuelven `garmin_dto_preview: null`. El estado puede ser `preview_ready` o `blocked`; en ambos casos `external_effect: false`. El DTO no se envía a MCP, no garantiza aceptación posterior de Garmin ni constituye publicación. La interfaz Next.js está en `/workouts` y permite crear, editar, revisar y eliminar definiciones locales.

El mapper actual admite running, ruta/MTB como cycling, fuerza y movilidad. La fuerza requiere `category` y `exercise_name` en los intervalos, con identificadores en mayúsculas y guiones bajos; las repeticiones se convierten en condición `reps`. Acepta duración en segundos/metros, rangos de FC, zona de FC declarada con nombre `Z1`–`Z5`, rangos de vatios y `% FTP` en ciclismo, y ritmo de running (transformado a m/s). Cadencia y nombres de zona que no resuelven a `Z1`–`Z5` se marcan como no soportados. No valida exhaustivamente los enums de ejercicios contra Garmin Connect; un DTO listo es una traducción estructural basada en la documentación upstream fijada, no una garantía de aceptación. Mantener esta lista alineada con [la auditoría del SHA upstream](upstream.md#contrato-de-escritura-de-workout-auditado-y-opt-in).

## Persistencia y reversión

La migración `0012` crea `workouts` con su árbol de pasos JSON y `workout_revisions` con snapshots previos. Las definiciones conservan el orden del árbol; un bloque repeat es atómico. La API aplica `0012` al inicio. Antes de actualizar una base real, detener la API y realizar una copia privada. Con la API detenida, `python -m alembic downgrade 0011` elimina workouts locales e historial; no modifica planes, ejercicios, actividades o perfil.

La migración `0013` añade el registro durable `workout_publications`, con hash de DTO/solicitud, clave idempotente, revisión confirmada, estados por paso, intentos e IDs externos o sintéticos. El registro se crea antes de avanzar por el gateway. Por defecto se usa `DemoGarminGateway`, con `external_effect: false` e IDs deterministas. El gateway Garmin real solo se construye con `GARMIN_MODE=real`, `APP_ENV=local` y `GARMIN_WORKOUT_WRITES_ENABLED=true`; entonces el endpoint vuelve a validar revisión/hash y exige `confirm=true`. Antes de repetir una creación se buscan workouts con el mismo nombre y DTO exacto. Si el resultado sigue ambiguo queda `unknown` y requiere revisión manual; la agenda se consulta por fecha/workout y su operación upstream es idempotente. El envío directo al reloj no está expuesto. La exclusión mutua sigue siendo por proceso: operar con un único worker local, sin escalar a varias instancias hasta tener coordinación distribuida. Una prueba manual real autorizada confirmó creación, reconciliación frente al redondeo numérico de Garmin y aparición en el calendario para el caso probado; no demuestra compatibilidad universal de todos los DTO, deportes o dispositivos. El envío directo al reloj sigue deshabilitado.

Al revertir, ejecutar `python -m alembic downgrade 0012` para quitar solo el registro de publicaciones; `downgrade 0011` elimina después también workouts e historial local.

Prueba sintética: `python -m pytest apps/api/tests/test_workouts_api.py apps/api/tests/test_demo_migration.py -q`.
