# Perfil local del atleta

El perfil propio de la aplicación es independiente del perfil de Garmin. `GET /api/profile` devuelve el perfil de la cuenta activa o `null` cuando todavía no existe. `PUT /api/profile` reemplaza el perfil completo después de validarlo. La página `/profile` permite editarlo; guardar solo cambia la configuración local y no llama a MCP.

El contrato admite nombre visible opcional, zona horaria IANA, sistema de unidades, objetivo libre, FTP y frecuencia cardíaca máxima opcionales, sensores declarados, zonas de entrenamiento y disponibilidad semanal. Las cinco disciplinas usan identificadores estables: `road_cycling`, `mountain_biking`, `running`, `strength` y `mobility`. Los días se numeran de 0 (lunes) a 6 (domingo). Cada zona conserva `source=user_declared` y una fecha opcional `effective_from`; una zona sin fecha no se presenta como vigente desde una fecha inventada.

Todos estos valores tienen fuente `user_declared`. La aplicación no calcula ni rellena FTP, frecuencia cardíaca máxima o zonas ausentes. Rechaza zonas con límites invertidos o solapados dentro de la misma disciplina y métrica, días duplicados, zonas horarias desconocidas y campos no reconocidos.

La migración `0009` crea `athlete_profiles`, con una fila por cuenta. La API guarda el documento validado como JSON para mantener atómica la configuración inicial. Ejecutar la aplicación mediante `python -m apps.api.app.serve` aplica la migración automáticamente. Antes de actualizar una base real, detener la API y copiar privadamente `data/garmin_real.db`. `python -m alembic downgrade 0008` elimina la tabla y todo perfil guardado.

El calendario y los planes manuales se gestionan en `/plan`; los workouts locales, su editor y el preview están en `/workouts`. Sus contratos se describen en [calendario y planes](planning-calendar-api.md) y [workouts](workouts-api.md). El calendario y el perfil no sincronizan por sí mismos con Garmin. La publicación de un workout es un flujo separado con preview, confirmación y verificación; no convierte una sesión planificada en una actividad realizada.
