# Revisión semanal del plan

La revisión semanal genera una propuesta durable para un plan, con diff, evidencia y versión del PlanEngine. La propuesta permanece pendiente hasta que la persona la acepta o la rechaza en la página local `/plan`. Aceptar aplica únicamente altas y cambios al plan SQLite; rechazar o cancelar no cambia sesiones. Ningún job crea ni publica workouts en Garmin.

## Uso local

- En `/plan`, pulsa **Preparar revisión de esta semana**. La semana debe estar dentro del rango del plan.
- Revisa cada alta o cambio, sus motivos y datos de soporte. Las sesiones completas, descansos, sesiones pospuestas, semanas con datos insuficientes y sesiones con ejercicios o workouts incompatibles se conservan para revisión manual.
- Usa **Aceptar cambios** o **Rechazar**. Si el plan cambió desde que se preparó la propuesta, la aprobación se marca obsoleta y no aplica ningún cambio.
- En **Programación semanal opcional**, activa un día, hora y zona IANA; `America/Bogota` es el valor inicial. **Pausar temporalmente** conserva la configuración sin generar jobs. Desactivar apaga el horario.

La API local debe permanecer ejecutándose para disparar el horario. El proceso consulta el reloj cada 30 segundos y agenda la semana siguiente una sola vez por plan y semana. Un job en cola se guarda antes de procesarse; si la API reinicia mientras está en ejecución, su estado vuelve a cola y continúa al arrancar. Los jobs se deduplican por cuenta y clave; el scheduler no crea otro job en cada consulta.

Rutas principales:

- `PUT /api/plans/{plan_id}/review-schedule`: configurar horario, pausa y zona horaria.
- `POST /api/plans/{plan_id}/reviews` con `{"week_start":"YYYY-MM-DD"}`: crear o recuperar job de esa semana.
- `GET /api/plans/{plan_id}/reviews`: consultar propuestas recientes.
- `POST /api/plans/{plan_id}/reviews/{job_id}/accept|reject|cancel`: decisión explícita.

## Límites y recuperación

- Un diff solo agrega sesiones o modifica la disciplina/duración cuando no rompe un workout vinculado. No propone borrar sesiones ni reescribir workouts. Las altas usan fuente `plan_engine` y quedan como sesiones locales `planned`.
- La aprobación actualiza revisiones de sesión y del plan en una única transacción SQLite. El job conserva el snapshot del diff aceptado/rechazado como auditoría.
- Sin objetivo, disponibilidad o historial suficiente, el job termina en `needs_input` con razones y evidencia; no crea cambios pendientes.
- El horario es local al proceso y no se ejecuta si el computador o la API están apagados. Al reiniciar, se recuperan los jobs ya creados; no se simula disponibilidad permanente.
- La migración `0020` añade `plan_review_schedules` y `plan_review_jobs`. Antes de revertirla, respalda la base; el downgrade elimina esas tablas y las propuestas guardadas.
