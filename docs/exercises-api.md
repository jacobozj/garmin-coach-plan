# Ejercicios locales para fuerza y movilidad

Los ejercicios de esta API son prescripciones manuales asociadas a una sesión planificada. No se guardan como actividad realizada ni como workout Garmin. `source` siempre es `manual`; las operaciones no llaman a MCP. Las ejecuciones reales se registran por separado mediante `/executions` y `/api/executions`; véase [contrato de ejecuciones](executions-api.md). Sus agregaciones en el resumen y reportes quedan pendientes en [issue #77](https://github.com/jacobozj/garmin-coach-plan/issues/77).

## Endpoints

Todos requieren el plan y la sesión de la cuenta activa:

- `GET /api/plans/{plan_id}/sessions/{session_id}/exercises`: lista por `ordinal`.
- `POST /api/plans/{plan_id}/sessions/{session_id}/exercises`: crea un ejercicio.
- `GET`, `PATCH` y `DELETE /api/plans/{plan_id}/sessions/{session_id}/exercises/{exercise_id}`: consulta, edición y eliminación.
- `PUT /api/plans/{plan_id}/sessions/{session_id}/exercises/reorder` con `{"exercise_ids":[...]}`: asigna un orden completo, sin IDs repetidos ni omitidos.

La sesión debe ser de `strength` o `mobility`; otra disciplina devuelve HTTP 409. Una sesión o ejercicio de otra cuenta se trata como inexistente.

El cuerpo de creación admite `name` y opcionalmente `ordinal`, `body_region`, `instructions`, `sets`, `repetitions`, `load_kg`, `duration_seconds` y `rest_seconds`. En edición se admiten esos campos parcialmente. Los campos omitidos permanecen sin cambios; `null` significa que el dato no está registrado. Cero se conserva como cero en valores para los que tiene sentido, por ejemplo `rest_seconds: 0` o `load_kg: 0`. No se calculan series, cargas ni duración.

Un ejercicio devuelto contiene `id`, `session_id`, `ordinal`, los campos de prescripción, `source`, `created_at` y `updated_at`. El ordinal se asigna al final si no se especifica. No se permiten dos ejercicios con el mismo ordinal; usa `reorder` para cambiar posiciones.

La migración `0011` crea `planned_exercises`; `python -m apps.api.app.serve` la aplica al arrancar. Antes de actualizar una base real, detén la API y conserva una copia privada. `python -m alembic downgrade 0010` elimina los ejercicios locales.
