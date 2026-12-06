# Ejecuciones locales de fuerza y movilidad

La página `/executions` permite crear, revisar, corregir y eliminar registros de ejercicios realmente realizados. Estos registros son independientes de `planned_exercises` (prescripción), `planned_sessions` (calendario) y actividades sincronizadas de Garmin. Guardar una ejecución solo escribe en la base SQLite local y nunca llama a Garmin MCP.

El registro requiere fecha local, disciplina (`strength` o `mobility`), nombre de sesión y al menos un ejercicio. El nombre del ejercicio es obligatorio; región corporal, duración, notas, repeticiones y carga son opcionales donde corresponda. Una ejecución de fuerza necesita al menos una serie por ejercicio, pero repeticiones y carga de cada serie pueden quedar vacías. Una ejecución de movilidad se anota por ejercicio y duración opcional; no acepta series de fuerza.

## Vínculos explícitos

Una ejecución puede guardarse sin vínculo. Opcionalmente puede enlazarse con una sesión del plan ya marcada `completed` o con una actividad Garmin que ya exista en la caché local, siempre de la misma cuenta y disciplina. No se permiten ambos vínculos a la vez. No se infiere que una sesión o actividad coincida con una ejecución. Editar o borrar la ejecución no cambia la prescripción ni la actividad Garmin vinculada.

## API

- `GET /api/executions?from_date=&to_date=&sport=&limit=`: lista hasta 500 registros, con filtros inclusivos de fecha y disciplina.
- `POST /api/executions`: crea un registro y responde `201`; incluye `external_effect: false`.
- `GET /api/executions/{execution_id}`: consulta un registro de la cuenta activa.
- `PUT /api/executions/{execution_id}`: reemplaza sus campos y ejercicios.
- `DELETE /api/executions/{execution_id}`: elimina solo el registro local y responde `external_effect: false`.

Ejemplo de cuerpo para fuerza:

```json
{
  "local_date": "2026-12-03",
  "sport": "strength",
  "title": "Fuerza torso",
  "exercises": [
    {
      "name": "Press banca",
      "body_region": "Pecho",
      "sets": [
        {"repetitions": 8, "load_kg": 40},
        {"repetitions": 7, "load_kg": 40}
      ]
    }
  ]
}
```

Para movilidad, cada ejercicio puede llevar `duration_seconds` y `body_region`, y `sets` se omite. Los campos desconocidos, disciplinas distintas, series de movilidad y vínculos no válidos se rechazan. Cada objeto conserva `source=manual`; los valores ausentes no se convierten en cero.

La migración `0018` crea `exercise_execution_logs`. El arranque con `python -m apps.api.app.serve` la aplica automáticamente. Con la API detenida, `python -m alembic downgrade 0017` elimina la tabla y todos los registros de ejecución; conserva planes, prescripciones y actividades. Haz un backup privado antes de actualizar una base real.

Las pruebas de contrato y aislamiento están en `apps/api/tests/test_exercise_executions.py`; la migración reversible se cubre en `apps/api/tests/test_demo_migration.py`. La página tiene pruebas E2E para crear, corregir y borrar fuerza, y registrar movilidad, con datos de demo.

El resumen y los reportes agregan los registros por cuenta y fecha local. Fuerza expone sesiones, series y tonelaje; el tonelaje suma solo series con repeticiones y carga presentes (carga cero válida). Movilidad expone sesiones, ejercicios y duración registrada por separado. Consulta [métricas analíticas](analytics-metrics.md) y [reportes](reports.md) para fórmulas, unidades y cobertura.
