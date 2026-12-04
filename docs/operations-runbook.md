# Operación local y recuperación

Este runbook aplica al uso local descrito en [deployment.md](deployment.md). La app escucha en loopback; no habilita acceso remoto. Usa la demo cuando el diagnóstico no requiera una cuenta Garmin. No copies a issues, chats ni capturas respuestas completas, logs, `.env`, IDs de actividad, rutas, FIT o datos de salud.

## Comprobaciones iniciales seguras

1. Comprueba que la API responde: `Invoke-RestMethod http://127.0.0.1:8000/healthz`.
2. Abre `http://localhost:3000` y consulta el estado de conexión en la interfaz. Si necesitas más detalle, consulta `Invoke-RestMethod http://127.0.0.1:8000/api/connection`. `garmin_tokens_present` solo indica que existe el archivo local; el inicio de MCP no valida las credenciales de Garmin.
3. Confirma el modo configurado sin imprimir el `.env`. No uses `Get-Content .env`, `env`, `set`, volcados de configuración ni logs completos como diagnóstico.
4. Registra para soporte únicamente el síntoma, modo demo/real, hora aproximada, acción intentada y estado visible (`partial`, `needs_auth`, `unknown`, etc.). Omite nombres, fechas exactas de actividad e identificadores externos.
5. Para un resumen agregado de fallos recientes, ejecuta `Invoke-RestMethod http://127.0.0.1:8000/api/diagnostics/operations` en la misma máquina. El endpoint solo acepta la app en modo local y solicitudes loopback.

Si la API no responde, revisa primero que la terminal de Python siga activa. Reiníciala desde la raíz del repositorio con `.\.venv\Scripts\python.exe -m apps.api.app.serve`; para detenerla usa `Ctrl+C`. La web se ejecuta por separado con `npm run dev` en `apps/web`.

## Indicadores disponibles

La aplicación ya ofrece comprobaciones locales, no un sistema de monitorización central:

| Indicador | Fuente | Interpretación |
|---|---|---|
| API viva | `GET /healthz` | `status: ok` confirma que FastAPI responde; no prueba que MCP o SQLite puedan leer datos. |
| Conexión Garmin/MCP | `GET /api/connection` o indicador de la interfaz | `mcp_state` describe la sesión local (`starting`, `ready`, `unavailable`). `mcp_ready` confirma el canal MCP, no la autenticación Garmin. `garmin_tokens_present` solo indica presencia del archivo; `garmin_auth_status` permanece `unverified` en esta capa. |
| Última operación MCP | `GET /api/connection` | `mcp_last_operation` usa etiquetas permitidas; `mcp_last_duration_ms` y las marcas de tiempo son del proceso actual y no se persisten. `startup_failed` indica que no arrancó; `request_failed` limpia la sesión rota; `tool_error` indica que MCP respondió con error pero el canal sigue activo. No compartas la respuesta completa. |
| Última sincronización completada | `GET /api/cache-status` o portada | Indica última finalización de actividades y recuperación junto con zona horaria; vacío significa que aún no hay job exitoso. |
| Progreso/resultado de un job | La interfaz o `GET /api/sync/{job_id}` y `GET /api/recovery/sync/{job_id}` | Distingue trabajo en curso, `succeeded`, `partial` y `needs_auth`. No compartas IDs de job de datos reales. |
| Diagnóstico agregado y tamaño SQLite | `GET /api/diagnostics/operations` | Cuenta estados recientes de sync, recuperación y publicaciones; devuelve bytes actuales del archivo principal SQLite y su WAL, si se pueden medir. No devuelve rutas, filas, IDs ni errores. |
| Historial de publicación | `GET /api/publications/{operation_id}/history` | Muestra transiciones locales por componente, intento, hora UTC y código de error estable. Omite el DTO, claves de idempotencia e IDs externos; el endpoint filtra por cuenta. |

El diagnóstico agregado usa una ventana móvil de 30 días, calculada desde `created_at` UTC de jobs/publicaciones. Sus contadores y tamaños se consultan bajo demanda y no se guardan como telemetría. El tamaño expresa bytes ocupados por el archivo principal y `-wal`; no es espacio libre del disco ni una predicción de crecimiento. Para bases en memoria, no SQLite o inaccesibles, `database_files.status` es `unavailable` sin exponer ruta o error del sistema. No informa fechas ni actividad de salud, errores detallados ni una comprobación de integridad SQLite. El estado MCP separado en `/api/connection` es volátil, limitado a etiquetas y códigos allowlisted y no incluye argumentos, respuestas, IDs de actividad ni rutas. No es un sistema de alertas o monitorización central. El diagnóstico agregado no se expone en `APP_ENV=cloud` ni a clientes con IP no loopback; no existe envío ni recolección remota. Para reportar un fallo conserva solo el síntoma y contadores pertinentes, no el JSON entero.

## Fallos frecuentes

| Síntoma | Diagnóstico no sensible | Recuperación | Escalar cuando… |
|---|---|---|---|
| La página no carga o muestra error de conexión | Comprueba `/healthz`; revisa que las terminales de API y web sigan ejecutándose y sus puertos locales estén disponibles. No compartas la salida completa de terminal. | Reinicia primero la API y luego la web. Conserva SQLite; no borres `data/` como prueba. | `/healthz` falla tras reiniciar, hay errores repetidos de migración o la API vuelve a cerrarse. |
| MCP aparece «conectando» o «no disponible» | Consulta `GET /api/connection`: `startup_failed` = proceso MCP no inició; `request_failed` = una solicitud rompió el canal y la API limpió la sesión; `tool_error` = MCP respondió, pero la herramienta devolvió error y el canal sigue activo. `mcp_ready` describe el canal, no autenticación Garmin. | Para `startup_failed` o `request_failed`, revisa que esté instalado el extra fijado `[garmin]` y reinicia la API. Para confirmar autenticación, usa `scripts/connect-garmin.ps1 -Verify`; si expiró, usa `-ForceReauth` en terminal interactiva y reinicia. No compartas credenciales ni códigos MFA. | La verificación interactiva falla, la cuenta está limitada o MCP sigue sin conectar tras reautenticar y reiniciar. |
| Sincronización queda `partial` o `needs_auth` | Revisa el estado del job en la interfaz y el estado de conexión. `partial` indica que la lectura no terminó; `needs_auth` requiere renovar la sesión. | Espera a que MCP termine de iniciar; los jobs interrumpidos se reanudan al reiniciar la API. Para `needs_auth`, sigue el flujo interactivo anterior. Luego usa la acción normal de sincronización y comprueba el estado final. | El mismo job no progresa después de reiniciar/reintentar, aparecen duplicados o la caché previa deja de estar disponible. No borres ni edites manualmente SQLite. |
| Publicación muestra `unknown` o un resultado ambiguo | `unknown` significa que no se pudo verificar si Garmin recibió la operación. Consulta el estado local de la operación y busca el workout/agenda en Garmin Connect usando la interfaz normal. No pegues su DTO o IDs en tickets públicos. | No vuelvas a crear ni a enviar la misma operación a ciegas. Reintenta solo después de que la interfaz indique que el resultado es reconciliable y la revisión confirme el estado externo. Si el estado no se puede reconciliar, conserva el registro para revisión manual. | No hay evidencia concluyente en Garmin Connect, aparece una duplicación o la operación permanece ambigua. Las pruebas y CI deben usar el gateway simulado. |
| La caché no refleja una lectura reciente o la base no abre | Distingue fallo de conexión de MCP de fallo de SQLite: `/healthz` verifica la API, no la integridad de la base. Anota el mensaje resumido de la interfaz, sin compartir trazas ni base de datos. | Detén la API. No borres archivos SQLite ni reviertas migraciones para experimentar. Sigue el procedimiento probado de [backup/restauración SQLite](sqlite-backup-restore.md), que restaura siempre a una ruta nueva fuera del repositorio. | Hay error de integridad, migración incompleta, pérdida de datos o no existe una copia segura conocida. |

## Actualizar el contrato de Garmin MCP

La versión instalada está fijada en el extra `garmin` de `pyproject.toml` y en `uv.lock`. La versión actual y las capacidades verificadas están en [upstream.md](upstream.md). Un cambio del upstream va en una rama/PR propia; este procedimiento no autoriza cambiar la versión actual, autenticar, consultar datos personales ni hacer escrituras.

1. Desde `develop`, crea una rama `chore/f5-garmin-mcp-<issue>`. Registra en la descripción del PR el SHA anterior y el candidato completo. No cambies el core upstream ni subas tokens.
2. Cambia la referencia del paquete en `pyproject.toml` al SHA candidato y actualiza el lock con `uv lock`. En la misma rama, actualiza los metadatos `SHA`/`UPSTREAM_SHA` de ambos scripts de auditoría para que el snapshot generado no atribuya contratos al SHA anterior. Revisa el diff de `pyproject.toml`, `uv.lock` y los scripts; el lock debe resolver exactamente el candidato.
3. Instala en un entorno aislado con `uv sync --locked --extra test --extra garmin`. No reutilices una sesión autenticada ni la carpeta local de tokens.
4. Ejecuta `uv run --locked python scripts/audit_upstream.py` y `uv run --locked python scripts/audit_workout_publication_contract.py`. Ambos scripts crean un directorio de tokens vacío y solo hacen `initialize`/`tools/list`; no invocan operaciones Garmin. Registra si cambian nombres o esquemas y revisa los snapshots saneados en `docs/contracts/`.
5. Compara los snapshots contractuales con la versión anterior y documenta cambios, capacidades retiradas, campos incompatibles y límites. Si cambia el conjunto de herramientas, revisa/actualiza las allowlists esperadas en los scripts tras comprobar el contrato del candidato; nunca amplíes la allowlist de llamadas de lectura sin necesidad y justificación. Si una herramienta desaparece o cambia su esquema, detén la actualización hasta adaptar la integración y sus pruebas contractuales.
6. Ejecuta `uv run --locked python -m pytest -q`; para la app web, `npm ci`, `npm run typecheck`, `npm run build` y `npm run test:e2e` en `apps/web`. CI usa demo/fixtures y no credenciales Garmin.
7. La comprobación de lectura con una cuenta autorizada es opcional y requiere autorización concreta para esa lectura. Limítala a los campos/actividad necesarios, no guardes respuestas privadas y no la conviertas en requisito para publicar el PR. Nunca pruebes escritura real durante la actualización.

### Rollback

El rollback se prueba sin cambiar la dependencia vigente: en un checkout de ensayo desechable, toma la rama de actualización y revierte su commit con `git revert <commit-de-actualización>`. Verifica que `pyproject.toml`, `uv.lock`, los SHA/allowlists de ambos scripts y los snapshots vuelvan al SHA/contratos previos; después ejecuta `uv sync --locked --extra test --extra garmin` y `uv run --locked python -m pytest -q`. Registra el resultado en el PR de actualización. No hagas reset/force-push de `develop` o `main`.

Si una versión candidata ya se integró y el CI o smoke check falla, abre un PR de reversión que restaure juntos la referencia de `pyproject.toml`, `uv.lock` y snapshots al SHA anterior; ejecuta los mismos comandos de instalación y pruebas antes de integrar. No continúes usando el upstream fallido mientras la rama de reversión esté pendiente.

## Privacidad, alcance y límites

- MCP debe permanecer como proceso local por `stdio`; no publiques sus puertos ni la base SQLite.
- No habilites `APP_ENV=cloud` como sustituto de autenticación de persona usuaria. El token interno API/web no establece una sesión privada para el navegador.
- No adjuntes a logs/issues datos Garmin, health, rutas, FIT, DTO de publicación, cookies, tokens o `.env`.
- El procedimiento probado de backup/restauración SQLite está en [sqlite-backup-restore.md](sqlite-backup-restore.md). Crea y valida una copia privada antes de actualizar una base real; evita downgrades exploratorios.
- Actualización/rollback del paquete no actualiza el core Garmin ni hace despliegue remoto.
