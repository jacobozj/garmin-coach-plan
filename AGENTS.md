# Instrucciones para agentes — Garmin Coach

Este repositorio desarrolla una aplicación personal de análisis y planificación deportiva conectada a Garmin. Antes de cambiar código o documentación, lee `GARMIN_COACH_PLAN.md` y comprueba el estado real del repositorio. La especificación define el alcance y los criterios de aceptación; `docs/deployment.md` fija la prioridad local y `docs/GITHUB_WORKFLOW.md` define cómo registrar y revisar el trabajo en GitHub. Si un detalle propuesto aún no está implementado, trátalo como propuesta, no como capacidad existente.

## Prioridades de trabajo

1. Avanza por las fases 0 a 5 del plan, con entregables ejecutables y verificables. La fase 6 (coach conversacional y adaptación automática) queda para después del MVP.
2. Reutiliza `Taxuspt/garmin_mcp` como servicio externo fijado a una versión o SHA comprobado. No copies ni modifiques su core. Antes de integrar una operación, verifica las herramientas, esquemas y respuestas de la versión elegida; documenta capacidades y límites reales.
3. Mantén separadas las actividades realizadas, los entrenamientos planificados y los workouts publicados. Usa un adaptador `GarminGateway` entre el dominio y MCP. Evita llamadas directas desde el frontend a Garmin o MCP.
4. Construye primero con datos sintéticos claramente marcados y sincronización de solo lectura. La sincronización debe poder reanudarse y no duplicar registros. Toda escritura real a Garmin requiere vista previa, confirmación explícita del usuario y verificación del resultado; las pruebas y CI usan un MCP simulado.
5. Diseña para una persona y una cuenta inicialmente: español, unidades métricas, `America/Bogota` configurable, cinco disciplinas (ruta, MTB, running, fuerza y estiramientos), interfaz responsive y PWA privada. No inventes métricas cuando falten sensores o datos.

## Privacidad y seguridad

- Nunca solicites contraseñas, tokens ni códigos MFA por chat. Usa el flujo interactivo del proveedor.
- No incorpores al repositorio datos personales, rutas reales, archivos FIT privados, exportaciones, tokens, bases de datos ni `.env` con secretos. Las fixtures deben ser sintéticas o estar anonimizadas de forma comprobable.
- No registres credenciales ni respuestas sensibles. No expongas MCP ni la base de datos a Internet. Para acceso remoto, exige HTTPS y autenticación de la aplicación.
- No hagas escrituras reales a Garmin, publicaciones, despliegues o contrataciones externas por inferencia a partir de este archivo. Sigue la autorización concreta del usuario y el flujo de revisión del producto.

## Forma de implementar

- Inspecciona archivos, instrucciones y dependencias existentes antes de crear estructura. La estructura del apartado 4.3 del plan es orientativa hasta que haya código.
- Mantén cambios pequeños y enfocados. Añade pruebas que cubran el riesgo real del cambio, especialmente contratos MCP, sync idempotente, fechas/unidades, cálculos y publicación de workouts. No uses credenciales reales en CI.
- Fija versiones y deja documentadas las decisiones de arquitectura, las limitaciones de Garmin y los pasos de ejecución. Actualiza la documentación afectada cuando cambien contratos, métricas, despliegue o comportamiento.
- Ejecuta las verificaciones disponibles para los archivos modificados. Si una herramienta aún no existe, indícalo sin afirmar que pasó.
- Al cerrar cada fase, informa qué cambió, cómo se ejecuta, pruebas realizadas, limitaciones verificadas y siguiente paso. No declares completa una fase hasta cumplir su salida y criterios aplicables del plan.

## Trabajo en GitHub

Usa `docs/GITHUB_WORKFLOW.md` para issues, ramas, commits, pull requests y releases. La rama `main` representa el último estado integrable; no mezcles en un mismo PR trabajo de varias fases sin una razón documentada.
