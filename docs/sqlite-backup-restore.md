# Backup y restauración local de SQLite

Este procedimiento cubre los archivos SQLite locales de Garmin Coach. La base incluye información privada de entrenamiento y recuperación. La utilidad requiere elegir cada ruta explícitamente, usa la API de backup de SQLite para obtener un snapshot consistente y nunca sobrescribe destinos.

## Alcance de los archivos

- Por defecto, `GARMIN_MODE=demo` usa `data/garmin_demo.db` y `GARMIN_MODE=real` usa `data/garmin_real.db`. `DATABASE_URL` puede apuntar a otra ubicación; identifica su ruta de forma local sin publicar `.env`.
- La base conserva actividades, detalles/splits y series curadas, métricas de sueño/recuperación, perfil, planes, notas y ejercicios, workouts, revisiones y operaciones de publicación. Un backup real debe tratarse como dato de salud privado.
- `.env`, `data/`, archivos SQLite, FIT y tokens están excluidos por `.gitignore`. Los tokens Garmin viven fuera del repositorio en `%LOCALAPPDATA%\GarminCoach\tokens`; la utilidad no los lee ni los copia.
- La configuración de backup y sus copias no se cifran por la aplicación. Elige una carpeta privada en un volumen/dispositivo con cifrado en reposo habilitado. No uses un directorio sincronizado o compartido sin cifrado y controles de acceso adecuados.

## Crear un backup

La carpeta de destino debe existir y estar fuera del repositorio. En PowerShell, crea una carpeta privada en un volumen protegido y ejecuta desde la raíz:

```powershell
$backupDir = Join-Path $env:LOCALAPPDATA 'GarminCoach\backups'
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
.\.venv\Scripts\python.exe scripts/sqlite_backup.py backup `
  --source .\data\garmin_real.db `
  --destination (Join-Path $backupDir 'garmin-real-2026-12-04.sqlite')
```

Para demo, cambia `--source` por `data/garmin_demo.db`. Si usas una ruta `DATABASE_URL` distinta, indica el archivo SQLite correspondiente. La fuente debe tener integridad válida y estar migrada a la revisión Alembic actual. SQLite crea una copia consistente incluso si la aplicación está leyendo o escribiendo; guarda el resultado solo si se completa la validación. La carpeta de destino debe estar en el mismo volumen local que su archivo temporal y admitir hard links para publicación atómica; si no, el comando falla sin sustituir un archivo existente.

El comando valida `PRAGMA integrity_check`, `PRAGMA foreign_key_check` y que `alembic_version` coincida con la revisión head de este checkout. Imprime solo el nombre del archivo y la revisión, no filas ni valores de la base.

## Restaurar a una ubicación nueva

La restauración no reemplaza bases y, como el backup, exige una ruta nueva fuera del repositorio en una carpeta existente:

```powershell
.\.venv\Scripts\python.exe scripts/sqlite_backup.py restore `
  --source (Join-Path $backupDir 'garmin-real-2026-12-04.sqlite') `
  --destination (Join-Path $backupDir 'restore-check.sqlite')
```

El backup y el archivo restaurado deben corresponder al head Alembic del checkout actual. Para validar una copia de otra versión, usa primero el checkout que la generó y después migra hacia delante siguiendo su procedimiento; no intentes un downgrade destructivo. El comando `restore` verifica integridad, referencias foráneas y revisión Alembic tanto del origen como de la nueva copia antes de finalizar. No apuntes la API real a una copia de ensayo.

Si vas a reponer una base real, conserva la actual con otro nombre fuera del repositorio antes de cambiar rutas. Detén API y web, valida la copia restaurada y solo entonces cambia manualmente el archivo activo. La utilidad no hace ese cambio. El primer arranque de la aplicación ejecuta migraciones pendientes; conserva siempre el backup preactualización hasta confirmar que la app abre y sus datos esperados están disponibles.

## Retención y tokens

- Conserva las tres copias más recientes que hayan pasado validación, si necesitas rotación manual; crea y valida la copia nueva antes de eliminar una antigua. No hay eliminación automática ni subida a nube.
- Etiqueta las copias por modo y fecha, sin nombres personales ni identificadores Garmin. Asegura la carpeta mediante permisos del usuario y cifrado del volumen.
- No incluyas `.env`, contraseñas, MFA ni `%LOCALAPPDATA%\GarminCoach\tokens` en estos backups. Tras restaurar, vuelve a autenticar Garmin desde el flujo interactivo si hace falta; nunca copies credenciales a un issue o al repositorio.
- Las copias de demo y reales se mantienen separadas. No mezcles datos reales en pruebas, fixtures ni una base demo.

## Prueba aislada y cambios de esquema

`apps/api/tests/test_sqlite_backup.py` crea bases migradas dentro de `tmp_path`, inserta únicamente una actividad y una publicación sintéticas, crea backup/restauración a rutas nuevas y comprueba `integrity_check`, head Alembic, estado sintético y rechazo de sobrescritura. No lee `data/`, la ruta `DATABASE_URL` del usuario, `.env` ni tokens. CI usa esa prueba con las demás pruebas API, en modo demo sin credenciales Garmin.

Antes de una migración real, detén la aplicación y crea/valida un backup. Si una migración falla, restaura ese backup en una ruta nueva bajo la versión de aplicación que lo produjo y corrige con una migración hacia delante; no uses `alembic downgrade` sin un ensayo sintético específico que demuestre qué datos elimina. El downgrade de revisiones puede borrar tablas o estado y no forma parte del procedimiento habitual de recuperación.

## Auditoría de publicaciones

La tabla `workout_publications` conserva una fila mutable con estado actual por etapa, contador de intentos, hashes, códigos de error estables e IDs externos necesarios para reconciliar. También conserva `dto_json` para reintentos/reconciliación; es información privada de entrenamiento. `workout_publication_events` guarda una bitácora append-only de estados por componente, intento, hora UTC y códigos de error estables. Se consulta mediante `GET /api/publications/{operation_id}/history`; la respuesta omite DTO, claves de idempotencia e IDs externos. El backup incluye ambas tablas. Esta bitácora no es un registro inviolable ante edición directa de SQLite: protege el historial frente al flujo normal de la aplicación.
