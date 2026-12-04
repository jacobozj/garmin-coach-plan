# Calendario local y planes manuales

La migración `0010` crea tres tablas propias de la aplicación. La migración `0014` añade a `planned_sessions` un vínculo opcional a workouts locales, con borrado que conserva la sesión y limpia la referencia:

- `training_plans`: rango, objetivo, estado y revisión del plan manual.
- `planned_sessions`: sesiones o descansos ubicados en una fecha local.
- `planned_session_revisions`: instantáneas anteriores conservadas al mover, posponer, editar o eliminar una sesión.

Estas tablas no son `activities` ni registros de publicación Garmin. Todos los recursos de este contrato tienen `source=manual`; crear, editar o borrar uno no llama a MCP y no produce efectos externos.

## Contrato

Los endpoints actuales son:

- `GET /api/plans?from_date=&to_date=&limit=`: lista planes que intersectan el rango.
- `POST /api/plans`: crea un plan local con `name`, `goal` opcional, `start_date`, `end_date` y estado `draft` o `planned`.
- `GET /api/plans/{plan_id}`: devuelve el plan y sus sesiones ordenadas.
- `PATCH /api/plans/{plan_id}`: edita el plan; no permite reducir el rango dejando sesiones fuera.
- `DELETE /api/plans/{plan_id}`: elimina el plan local, sus sesiones y revisiones; responde `external_effect=false`.
- `POST /api/plans/{plan_id}/sessions`: crea una sesión dentro del rango del plan.
- `PATCH /api/plans/{plan_id}/sessions/{session_id}`: mueve o edita una sesión y conserva la versión anterior.
- `DELETE /api/plans/{plan_id}/sessions/{session_id}`: elimina solo la sesión local, conservando su última instantánea mientras exista el plan.
- `GET /api/plans/{plan_id}/sessions/{session_id}/revisions`: historial anterior y versión actual, si todavía existe.

Una sesión admite las cinco disciplinas estables (`road_cycling`, `mountain_biking`, `running`, `strength`, `mobility`) y los estados `draft`, `planned`, `rest`, `postponed` y `completed`. Un descanso usa `sport=null`. `duration_minutes` y `start_time` son opcionales; la API no inventa valores ausentes. `workout_id` puede vincular una definición local de workout solo cuando pertenece a la misma cuenta y su disciplina coincide. El vínculo aparece en el calendario y permite abrir el editor y preview; no publica ni modifica Garmin.

Al borrar una definición de workout, las sesiones vinculadas permanecen en el calendario, se desvinculan y guardan una revisión con el vínculo anterior.

Las fechas y horas son locales y cada respuesta de plan incluye la zona IANA configurada por `APP_TIMEZONE` (por defecto `America/Bogota`). No se almacena una conversión UTC falsa para una sesión que todavía es solo planificación.

## Vínculo con actividades

`matched_activity_id` es opcional y solo puede asignarse a una sesión `completed`. La API comprueba que el ID externo de la actividad pertenezca a la misma cuenta. No realiza coincidencias automáticas por fecha, deporte o duración; el vínculo siempre es explícito.

## Migración y reversión

`python -m apps.api.app.serve` aplica todas las migraciones pendientes. Antes de actualizar una base real, detener la API y copiar privadamente `data/garmin_real.db`. Con la API detenida, `python -m alembic downgrade 0013` revierte solo el vínculo a workouts (0014) y conserva planes/sesiones. `python -m alembic downgrade 0009` revierte todas las tablas añadidas desde la fase de planes —incluidos ejercicios, workouts e historial de publicaciones—; no modifica actividades realizadas ni el perfil del atleta.

Los pasos estructurados y el preview local de workouts están descritos en [workouts-api.md](workouts-api.md). Este corte no implementa publicación Garmin desde el calendario.
