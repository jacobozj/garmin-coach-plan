# Vista previa del PlanEngine

`POST /api/plans/proposals/preview` genera una propuesta local para revisión. Lee el objetivo y la disponibilidad declarados en `/api/profile`, actividades guardadas y ejecuciones manuales de fuerza/movilidad. No crea ni cambia `TrainingPlan`/`PlannedSession`, no publica workouts y no llama a Garmin.

Ejemplo:

```powershell
Invoke-RestMethod -Method Post 'http://127.0.0.1:8000/api/plans/proposals/preview' `
  -ContentType 'application/json' `
  -Body '{"start_date":"2026-12-14","weeks":1,"recovery_rest_dates":["2026-12-16"]}'
```

El período es de 1 a 4 semanas. `recovery_rest_dates` es una lista opcional de días que la persona marca para descanso; fechas duplicadas o fuera del período se rechazan. La respuesta contiene la versión del motor, un fingerprint SHA-256 de las entradas normalizadas, la fuente de cada conjunto de datos (incluido `synthetic_fixture` en modo demo), el resumen del historial, las razones, los campos faltantes y una entrada por día. `kind` puede ser `session`, `rest`, `unchanged` o `needs_input`.

## Reglas de versión 1.0.0

- El historial considera los 28 días anteriores a la fecha inicial, nunca fechas futuras respecto al período. Para habilitar personalización requiere al menos cuatro sesiones en un intervalo de 14 días o más. Es un umbral operativo para evitar personalizar con muy pocas observaciones, no una validación clínica ni una recomendación de carga.
- El deporte debe coincidir con la preferencia declarada y tener historial reciente. Las sesiones de Garmin con duración usan la mediana reciente por disciplina, limitada por los minutos disponibles y por el promedio semanal observado en los 28 días previos, repartido entre los días preferidos para ese deporte. No se propone intensidad, progresión semanal ni carga fisiológica.
- El objetivo libre se conserva y se devuelve como contexto para la revisión. La versión 1.0.0 todavía no interpreta texto libre para elegir una plantilla o periodización específica del objetivo.
- Las ejecuciones manuales cuentan como evidencia de práctica, pero no tienen una duración inferible en el modelo actual. Si una disciplina solo tiene esos registros, el motor solicita duración u otra evidencia en vez de inventarla.
- Si faltan objetivo, disponibilidad, historial o preferencia deportiva, la respuesta usa `needs_input`; no inventa valores. Una fecha con sesión existente se devuelve como `unchanged`. Los días sin disponibilidad se marcan como descanso.
- Las restricciones de recuperación de esta versión son explícitas y declaradas por la persona mediante `recovery_rest_dates`. El motor no convierte métricas de sueño, readiness, HRV o pulso en días de descanso automáticamente.

Los cambios en estas reglas requieren actualizar `PLAN_ENGINE_VERSION` y sus tests. Este endpoint solo genera una vista previa; aceptar la propuesta y convertirla en sesiones del plan es una operación separada que requiere confirmación explícita.
