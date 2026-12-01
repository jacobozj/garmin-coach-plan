# Dependencia Garmin MCP — auditoría de fase 0

**Origen:** [Taxuspt/garmin_mcp](https://github.com/Taxuspt/garmin_mcp)  
**SHA fijado:** `a2ca5fcac34524b83814fe2fcf3d479f8a75983f` (consultado 2026-11-30)  
**Licencia:** MIT (`LICENSE` upstream)  
**Runtime:** Python >=3.10; aplicación local con Python 3.12+.  
**Dependencias principales declaradas en ese SHA:** `garminconnect==0.3.2`, `mcp>=1.28.1,<2`, `fitparse>=1.2.0`, `requests==2.33.0`, `python-dotenv==1.2.2`.

El extra Python `[garmin]` instala ese commit directamente y el backend lo inicia como subproceso MCP por `stdio`. No se copia ni modifica el core. El servidor registra herramientas antes de que termine el login; `tools/list` puede funcionar sin sesión Garmin, pero una llamada real de lectura requiere autenticación. La allowlist de runtime contiene solo `get_activities`, `get_activity`, `get_full_name`, `get_user_profile`, `get_unit_system` y `get_heart_rate_zones`.

## Matriz de capacidades comprobadas en código upstream

| Necesidad | Herramienta en el SHA | Estado en esta app |
|---|---|---|
| Listar actividades paginadas | `get_activities(start, limit)`; límite upstream 100 | Integrada y comprobada con cuenta autorizada. |
| Detalle de actividad | `get_activity` | Disponible upstream; aún no integrada. |
| Perfil y unidades | `get_user_profile`, `get_unit_system`, otras | Disponible upstream; aún no integrada. |
| Métricas de salud y entrenamiento | Herramientas `get_*` por dominio | Disponibles según datos de Garmin; aún no integradas ni verificadas con cuenta. |
| Descargar FIT/GPX/TCX | `download_activity_file` | Disponible upstream; no habilitada. Escribe archivo local. |
| Crear workout | `upload_workout` | Disponible upstream; escritura deshabilitada en esta fase. |
| Agendar workout | `schedule_workout` | Disponible upstream; escritura deshabilitada en esta fase. |
| Enviar a dispositivo | `push_workout_to_device` | Disponible upstream; escritura deshabilitada en esta fase. |
| Importar actividad completada | No se encontró `upload_activity` ni herramienta equivalente registrada | No soportada por esta integración; reevaluar antes de prometerla. |

Esta matriz procede del código del SHA fijado (`activity_management.py`, `workouts.py`, `devices.py`, `tool_annotations.py` y `tool_profiles.py`). Se ejecutaron `initialize` y `tools/list` por stdio con una allowlist de seis lecturas y sin llamar a Garmin. Los esquemas reales están en [contracts/garmin_read_tools.json](contracts/garmin_read_tools.json); el comando reproducible es `python scripts/audit_upstream.py` en un entorno con ese SHA upstream instalado. La lectura real paginada se comprobó con una cuenta autorizada; no se registran datos personales de esa prueba en el repositorio.

El gateway local se probó por `stdio`: `initialize` y `tools/list` devolvieron seis herramientas sin tokens Garmin. También se verificó una sincronización real exitosa. No se ejecutaron escrituras.

`get_activities` en este SHA devuelve algunos fallos como texto (`Error retrieving activities: ...`) aunque MCP marque `isError=false`. El adaptador clasifica mensajes de autenticación, límite de solicitudes y fallos transitorios sin devolver el texto original a la API. Este contrato no incluye `Retry-After` estructurado; la sincronización usa esperas locales para reintentar y conserva el checkpoint si los intentos se agotan.

## Actualización

En una rama propia, cambiar el SHA del extra `[garmin]`, registrar SHA antiguo/nuevo, ejecutar `tools/list`, comparar nombres y esquemas con el snapshot, probar la lectura en demo y con una cuenta autorizada, y verificar rollback. Nunca ejecutar escrituras reales durante esta comprobación. Volver al SHA anterior si cambian contratos o falla la integración.
