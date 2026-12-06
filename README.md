# Garmin Coach Plan

Aplicación local para consultar Garmin Connect mediante [Taxuspt/garmin_mcp](https://github.com/Taxuspt/garmin_mcp) desde una interfaz propia. Usa Next.js para la web y FastAPI como cliente MCP por `stdio`. No requiere Docker. Incluye sincronización, análisis local, calendario, workouts, reportes y registros manuales; el coach conversacional queda para después del MVP.

## Iniciar la API de Python

Desde PowerShell, en la raíz del proyecto y con el entorno virtual ya creado:

```powershell
.\.venv\Scripts\python -m apps.api.app.serve
```

La API queda disponible en `http://127.0.0.1:8000`; su documentación interactiva está en `http://127.0.0.1:8000/docs` y el estado básico en `http://127.0.0.1:8000/healthz`. Mantén la terminal abierta mientras uses la aplicación y presiona `Ctrl+C` para detener el servidor.

## Fase 3 — perfil local

El primer corte de planificación añade `GET /api/profile` y `PUT /api/profile` para guardar perfil, zonas y disponibilidad semanal declarados por el usuario. No consulta ni escribe en Garmin. El contrato y la reversión de la migración están documentados en [docs/athlete-profile.md](docs/athlete-profile.md).

La vista `/plan` permite crear un plan local y organizar una semana con sesiones de ruta, MTB, running, fuerza, movilidad o descanso. Mover, posponer, completar o eliminar una sesión conserva revisiones locales; una actividad realizada solo se vincula mediante confirmación manual. La migración `0010`, el contrato y sus límites están en [docs/planning-calendar-api.md](docs/planning-calendar-api.md). Ninguna acción del calendario llama a Garmin MCP.

La API también permite crear y editar workouts estructurados con pasos, bloques repetidos, unidades explícitas y revisión local. `/workouts` incluye plantillas para las cinco disciplinas y un editor visual de pasos; cada plantilla crea una copia editable. `GET /api/workouts/{id}/preview` calcula duración conocida y genera localmente un DTO Garmin para los casos auditados; incompatibilidades o bases ausentes bloquean el DTO. Las sesiones del plan pueden enlazarse con workouts de su misma disciplina. Por defecto, la publicación sigue en modo simulado. Las escrituras reales solo se habilitan localmente con `GARMIN_MODE=real` y `GARMIN_WORKOUT_WRITES_ENABLED=true`; la interfaz vuelve a mostrar el preview y requiere confirmación explícita. La agenda se verifica en Garmin Connect antes de registrar éxito. El envío directo al reloj está desactivado porque no tiene reconciliación segura. Ver [contrato y límites](docs/upstream.md) y [docs/workouts-api.md](docs/workouts-api.md).

Las prescripciones de fuerza y movilidad permanecen asociadas al calendario; lo que realmente se hizo se registra aparte en `/executions`. La API `POST /api/executions` crea un registro manual local y `GET`, `PUT` y `DELETE /api/executions/{id}` lo consultan, corrigen o eliminan. Los vínculos a una sesión completada o actividad existente son explícitos y opcionales. Esto no llama a Garmin ni altera la rutina prescrita. La agregación de series, repeticiones y carga de estos registros en resumen/reportes está pendiente en issue #77. Contrato y migración: [docs/executions-api.md](docs/executions-api.md).

## Probar la interfaz en modo demo

Requiere Python 3.12+ y Node.js 22. Abrir PowerShell en la raíz del proyecto y usar dos terminales:

**Terminal 1 — API**

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e '.[test]'
.\.venv\Scripts\python -m apps.api.app.serve
```

**Terminal 2 — web**

```powershell
cd apps/web
npm ci
npm run dev
```

Abrir **http://localhost:3000** y pulsar «Sincronizar actividades». Aparecerán cinco actividades sintéticas —ruta, MTB, running, fuerza y estiramientos— con etiqueta de demostración. La API está en `http://127.0.0.1:8000/docs`. En demo, SQLite guarda la caché en `data/garmin_demo.db`.

El panorama de la portada resume las actividades guardadas de un período de 28 días por deporte. En modo real termina hoy según `APP_TIMEZONE`; en demo termina en la fecha de la actividad sintética más reciente, para que la muestra no caduque. Suma tiempo y distancia solo donde hay valores registrados y muestra cuántas sesiones aportan a cada total. `GET /api/overview?days=28` lee SQLite; no consulta Garmin al abrir la página. Los deportes sin sesiones y las métricas ausentes se indican explícitamente.

## Conectar Garmin en este computador

1. Cerrar la API demo si está corriendo. En la raíz, instalar la integración upstream fijada al SHA de [docs/upstream.md](docs/upstream.md):

   ```powershell
   .\.venv\Scripts\python -m pip install -e '.[test,garmin]'
   ```

2. Autenticarte de forma interactiva:

   ```powershell
   .\scripts\connect-garmin.ps1
   ```

   El comando oficial `garmin-mcp-auth` te pedirá credenciales y, si aplica, el código MFA **en esa terminal**. No los escribas en la web ni en el chat. Los tokens se guardan fuera del repositorio, en `%LOCALAPPDATA%\GarminCoach\tokens`. Para comprobarlos después: `.\scripts\connect-garmin.ps1 -Verify`.

3. Si aún no existe `.env`, copiar `.env.example` a `.env`. Editar `GARMIN_MODE=real` y dejar `DATABASE_URL=` vacío para usar la base real separada. Si ya tienes un `.env` de una versión anterior, edítalo sin sobrescribirlo. Después arrancar la API:

   ```powershell
   Copy-Item .env.example .env  # Solo si todavía no existe
   # Editar .env: GARMIN_MODE=real; DATABASE_URL=
   .\.venv\Scripts\python -m apps.api.app.serve
   ```

4. Dejar `npm run dev` activo en la segunda terminal y abrir **http://localhost:3000**. La pantalla mostrará si detecta tokens y si el subproceso MCP inició. Pulsar «Sincronizar actividades» y consultar el estado; los datos reales se guardan en `data/garmin_real.db`, separados de la demo. La lista admite búsqueda por nombre, deporte, fechas y páginas; cada actividad abre un resumen desde la caché. En esa página, «Consultar detalle» lee `get_activity` bajo demanda y guarda solo campos escalares curados en SQLite. Las vueltas y las series FIT también se consultan bajo demanda; la vista de series presenta gráficas SVG de campos estándar solo cuando el FIT contiene muestras y no incluye coordenadas. Ver [caché del detalle](docs/activity-detail-cache.md), [contrato de series FIT](docs/activity-series-contract.md) y [caché de potencia FIT](docs/activity-power-cache.md). Una sincronización posterior revisa al menos los 30 días anteriores a la actividad más reciente en caché y se detiene al llegar a una página anterior y completamente conocida. Si faltan fechas, recorre todo el historial disponible.

Si los tokens caducan, ejecutar `.\scripts\connect-garmin.ps1 -ForceReauth` y reiniciar la API. El SDK solo registra herramientas de lectura en esta etapa. No se envían workouts ni se modifican datos de Garmin.

Al reiniciar la API, las actividades y métricas ya guardadas en SQLite quedan disponibles mientras Garmin MCP se conecta en segundo plano. La web indica «conectando» durante ese arranque. Los jobs interrumpidos esperan a que termine el intento de conexión antes de reanudarse; si falla, la caché sigue siendo consultable y el estado de conexión muestra que MCP no está disponible.
La pantalla muestra la última sincronización completada de actividades y sueño en la zona horaria configurada. Si aún no terminó ninguna, lo indica sin inventar una fecha. `GET /api/cache-status` obtiene esas fechas desde SQLite y no consulta Garmin.
El panel de recuperación incluye una tendencia de duración de 28 días. Los días sin duración quedan vacíos; la media usa solo las noches con duración registrada y muestra cuántas fueron.

En el detalle de una actividad, las vueltas se consultan bajo demanda y se guardan separadas del resumen y del detalle escalar. La caché y sus límites están descritos en [docs/activity-splits-cache.md](docs/activity-splits-cache.md).

Para ciclismo, «Consultar potencia FIT» analiza el FIT original dentro del proceso MCP con una extensión local y el cliente Garmin ya autenticado. La API guarda únicamente timestamps y watts curados; nunca el archivo, mensajes FIT completos ni coordenadas. Visitas posteriores usan SQLite. Connect IQ se selecciona por `application_id`, `developer_data_index` y `definition_number`, sin tratar el nombre como identidad. Los metadatos de candidatos aparecen en el detalle para inspección local. La potencia normalizada no se calcula. Ver [contrato, límites y configuración](docs/activity-power-cache.md).

La PWA y su fallback offline se comprueban con una instancia demo aislada en los puertos 3013/8013. El test usa una SQLite temporal fuera del repositorio y Chrome instalado, y termina ambos procesos al finalizar:

```powershell
cd apps/web
npm run test:e2e
npm run test:e2e:pwa
```

El recorrido completo sincroniza y filtra las cinco disciplinas, abre detalle y vueltas, carga series FIT sintéticas, comprueba caché, métricas ausentes y estados vacíos, registra/corrige/elimina ejecuciones manuales de fuerza y movilidad, y revisa teclado y layouts móviles. `test:e2e:pwa` permite ejecutar únicamente las comprobaciones de instalación y offline.

El service worker solo guarda la pantalla offline y el icono público; no persiste HTML de actividades, respuestas de API ni otros datos deportivos en Cache Storage.

El corte de la sincronización incremental supone que Garmin devuelve las actividades de más reciente a más antigua. Cambios en actividades anteriores a la ventana de 30 días pueden requerir una revisión histórica explícita.
El botón «Revisar todo el historial de actividades» vuelve a recorrer todas las páginas disponibles desde el inicio, actualiza actividades existentes sin duplicarlas y reanuda desde el último checkpoint si la lectura se interrumpe. Si hay una sincronización pendiente de otro tipo, la API responde `409` hasta terminarla o reanudarla.

```powershell
Invoke-RestMethod -Method Post 'http://127.0.0.1:8000/api/sync/history'
```

Al iniciar la API con `python -m apps.api.app.serve`, Alembic aplica las migraciones pendientes. Antes de actualizar una base real, crea y valida un backup fuera del repositorio con la utilidad documentada en [docs/sqlite-backup-restore.md](docs/sqlite-backup-restore.md). Los downgrades Alembic pueden eliminar datos; no los uses como procedimiento normal de recuperación. El contrato de backup, restauración aislada y migración hacia delante también está en esa guía.

## Recuperación diaria inicial

La primera pulsación de «Sincronizar actividades» revisa también los últimos 90 días de sueño. Las siguientes sincronizaciones retoman desde la última ventana completada, con siete días de solapamiento; una ventana interrumpida se reanuda antes de iniciar otra. Se guardan únicamente duración (segundos), puntuación y frecuencia cardíaca en reposo cuando el resumen de Garmin las incluye. Un día sin medición queda vacío; no equivale a cero. La web muestra el progreso y un panel de los últimos siete días con su cobertura; lee la caché de SQLite, sin llamar a Garmin al cargar la página. Para probar un rango sintético en modo demo:

```powershell
Invoke-RestMethod -Method Post 'http://127.0.0.1:8000/api/recovery/sync?start_date=2026-11-23&end_date=2026-11-25'
Invoke-RestMethod 'http://127.0.0.1:8000/api/recovery?start_date=2026-11-23&end_date=2026-11-25'
```

Cada job de sincronización de recuperación admite hasta 90 días y conserva un checkpoint por fecha; la consulta `GET /api/recovery` admite hasta 31 días. Se comprobó una lectura real de una noche sin registrar sus valores. El botón «Ampliar historial de sueño» carga un tramo anterior de hasta 90 días por pulsación, hasta la fecha de la actividad más antigua guardada. Rellena huecos entre tramos completados y reanuda uno interrumpido. Para usar una fecha anterior a las actividades, indica el límite explícitamente:

`GET /api/recovery/recent?days=7` devuelve el período reciente según `APP_TIMEZONE` y marca los días sin medición; admite de 1 a 31 días. El panel presenta valores faltantes como guiones y distingue el modo demo de Garmin.

```powershell
Invoke-RestMethod -Method Post 'http://127.0.0.1:8000/api/recovery/sync/older?earliest_date=2020-01-01'
```

La cobertura histórica real de sueño aún depende de los datos que devuelva Garmin; una noche vacía no demuestra que no existan noches anteriores. La migración `0004` crea `daily_metrics` y `recovery_sync_jobs` al arrancar la API; revertirla con `python -m alembic downgrade 0003` elimina ambas tablas y sus datos, así que conserva una copia privada de la base antes de actualizar o revertir.

## Verificaciones

```powershell
.\.venv\Scripts\python -m pytest -q
cd apps/web
npm run typecheck
npm run build
```

Los detalles del producto están en [GARMIN_COACH_PLAN.md](GARMIN_COACH_PLAN.md). [docs/deployment.md](docs/deployment.md) registra la prioridad local y los temas pospuestos. La aplicación actual escucha en loopback; no la publiques con datos reales hasta implementar autenticación de usuario, HTTPS y respaldos.
