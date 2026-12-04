# Perfil local del atleta

La fase 3 comienza con un perfil propio de la aplicación, independiente de Garmin. `GET /api/profile` devuelve el perfil de la cuenta activa o `null` cuando todavía no existe. `PUT /api/profile` reemplaza el perfil completo después de validarlo.

El contrato admite nombre visible opcional, zona horaria IANA, sistema de unidades, objetivo libre, FTP y frecuencia cardíaca máxima opcionales, sensores declarados, zonas de entrenamiento y disponibilidad semanal. Las cinco disciplinas usan identificadores estables: `road_cycling`, `mountain_biking`, `running`, `strength` y `mobility`. Los días se numeran de 0 (lunes) a 6 (domingo). Cada zona conserva `source=user_declared` y una fecha opcional `effective_from`; una zona sin fecha no se presenta como vigente desde una fecha inventada.

Todos estos valores tienen fuente `user_declared`. La aplicación no calcula ni rellena FTP, frecuencia cardíaca máxima o zonas ausentes. Rechaza zonas con límites invertidos o solapados dentro de la misma disciplina y métrica, días duplicados, zonas horarias desconocidas y campos no reconocidos.

La migración `0009` crea `athlete_profiles`, con una fila por cuenta. La API guarda el documento validado como JSON para mantener atómica la configuración inicial. Ejecutar la aplicación mediante `python -m apps.api.app.serve` aplica la migración automáticamente. Antes de actualizar una base real, detener la API y copiar privadamente `data/garmin_real.db`. `python -m alembic downgrade 0008` elimina la tabla y todo perfil guardado.

Este corte no incluye todavía formulario web, calendario, generación de sesiones ni publicación a Garmin. Ninguno de los endpoints del perfil llama a MCP.
