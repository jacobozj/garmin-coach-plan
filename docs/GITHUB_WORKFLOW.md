# Metodología de trabajo en GitHub

Esta metodología acompaña a `GARMIN_COACH_PLAN.md`. Está pensada para un proyecto personal con una persona mantenedora y posibles agentes colaboradores. La aplicación local incluye una API FastAPI, una interfaz Next.js y pruebas automatizadas. `.github/workflows/ci.yml` valida los cambios de API, web y navegador en PR y en `develop`/`main`.

## 1. Fuente de verdad y tablero

- `GARMIN_COACH_PLAN.md`: alcance, arquitectura propuesta, fases 0–6 y criterios de aceptación.
- `AGENTS.md`: instrucciones operativas para agentes.
- Issues de GitHub: tareas concretas, hallazgos, decisiones pendientes y errores reproducibles.
- Pull requests (PR): unidad de cambio revisable, con evidencia de pruebas y efecto en el producto.
- `docs/decisions/`: decisiones de arquitectura que alteren contratos, persistencia, seguridad o despliegue, cuando exista esa carpeta.

Crear un milestone por fase (`F0 Integración` … `F6 Coach adaptativo`) y un issue por entregable verificable. Usar pocas etiquetas: `phase:0` … `phase:6`, `type:feature`, `type:bug`, `type:docs`, `type:chore`, `blocked`, `security`. No es necesario crear un Project board hasta que el volumen de issues lo justifique.

Cada issue debe indicar: objetivo observable, contexto y referencia al apartado del plan, alcance, criterios de aceptación, dependencias y datos o permisos necesarios. Si se descubre una limitación de Garmin, registrar la versión/SHA upstream y la evidencia; no convertir una suposición en requisito implementado.

## 2. Orden de entrega

| Fase | Resultado que habilita el siguiente trabajo |
|---|---|
| 0 | Auditoría de Garmin MCP, versión fijada, matriz de capacidades, esqueleto ejecutable y modo demo. |
| 1 | Histórico durable, normalización y sincronización incremental idempotente. |
| 2 | Interfaz móvil/escritorio con datos reales o demo identificable y PWA básica. |
| 3 | Plan, calendario, editor y flujo de publicación con confirmación y reconciliación. |
| 4 | Métricas y reportes trazables con cobertura y límites visibles. |
| 5 | Seguridad, backups, CI y lanzamiento privado de la PWA. |
| 6 | Coach conversacional y revisión adaptativa, después de validar el MVP. |

Trabajar en orden de dependencias, no por pantallas aisladas. Se puede preparar documentación o pruebas de una fase posterior sin declarar terminada la anterior. Cerrar un milestone solo cuando se cumple la salida de la fase y los criterios pertinentes de la sección 15 del plan.

## 3. Ramas y commits

- `main` representa el estado integrable. `develop` reúne el trabajo en curso y debe poder instalarse y ejecutarse con las instrucciones vigentes.
- Crear ramas cortas desde `develop`: `feat/f0-garmin-gateway`, `fix/f1-sync-duplicates`, `docs/github-workflow`. Una rama corresponde a un objetivo o issue.
- Hacer commits descriptivos en imperativo, por ejemplo `feat(api): add Garmin gateway contract` o `docs: document upstream capability audit`. El idioma de la descripción puede ser español; mantener consistencia dentro de cada PR.
- Evitar commits de secretos, bases de datos, FIT, archivos generados y grandes dumps. Si se filtra un secreto, revocarlo y limpiar el historial antes de continuar; borrar solo el último archivo no basta.
- Integrar mediante PR y squash merge cuando haya varios commits de exploración. Para cambios pequeños, un commit claro es suficiente. No reescribir `main` compartida.

## 4. Pull request y revisión

Abrir un PR contra `develop` cuando el cambio sea comprobable. Promover `develop` a `main` mediante PR para un hito estable. Un borrador sirve para exploración o trabajo incompleto. La descripción debe incluir:

```text
Objetivo / issue:
Cambio visible y alcance:
Cómo probarlo (comandos exactos):
Pruebas ejecutadas y resultado:
Impacto en datos, migraciones, seguridad y Garmin:
Limitaciones y trabajo pendiente:
Capturas móvil/escritorio (si cambia la UI):
```

La persona mantenedora puede revisar sus propios PR. Antes de integrar, comprobar el diff completo, los criterios del issue, cambios de esquema, dependencias, secretos y que la documentación siga siendo cierta. Si el PR altera contratos Garmin, adjuntar la versión upstream y el resultado de pruebas de contrato. Si altera cálculos, explicar fuentes, unidades y casos de datos ausentes. Si cambia UI, comprobar móvil, teclado y estados vacíos/error.

Un PR queda listo para merge cuando pasa las comprobaciones disponibles, tiene evidencia de una prueba manual pertinente cuando aplica y no deja tareas bloqueantes ocultas. No exigir una herramienta de CI que aún no exista: en las primeras fases, registrar los comandos manuales y añadir CI en cuanto haya código ejecutable. El CI debe usar fixtures sintéticas y MCP simulado, nunca la cuenta Garmin real.

## 5. Definición de terminado

Para cada issue o PR:

1. El comportamiento pedido funciona en el entorno pertinente y puede reproducirse.
2. Las pruebas cubren el riesgo específico del cambio; lint y tipos pasan cuando estén configurados.
3. Errores, datos ausentes y reintentos tienen resultado explícito; no se muestra éxito Garmin sin confirmación verificable.
4. Se actualizan documentación, migraciones y `.env.example` si cambian instalación o configuración, sin incluir valores privados.
5. El PR explica limitaciones conocidas y enlaza issues posteriores cuando el trabajo se difiere.

Para una fase, además, cumplir su salida descrita en el plan y publicar un resumen reproducible: cambios, comandos de arranque, pruebas, capacidades confirmadas, limitaciones y fase siguiente.

La CI instala dependencias fijadas con `uv.lock` y `package-lock.json`, ejecuta pytest, typecheck, build y Playwright E2E/PWA. El backend de prueba usa `GARMIN_MODE=demo`, escrituras desactivadas y un directorio de tokens vacío; no configura secretos ni escribe a Garmin. Los E2E requieren Chrome instalado por Playwright.

## 6. Integración Garmin y cambios delicados

- Tratar `Taxuspt/garmin_mcp` como dependencia externa fijada. Toda actualización va en un PR propio con SHA anterior/nuevo, diferencias de herramientas/esquemas, pruebas de contrato y forma de volver a la versión anterior.
- Separar demo, lectura real y escritura real. Las pruebas automatizadas no escriben en Garmin. Una prueba manual de escritura requiere consentimiento explícito del usuario para la operación concreta, vista previa del contenido y verificación del ID/estado externo; documentar el resultado sin datos sensibles.
- Migraciones de base de datos y cambios de sincronización deben explicar respaldo, reanudación, idempotencia y reversión. Para un timeout de escritura, reconciliar antes de reintentar para evitar duplicados.
- Revisar especialmente privacidad de salud/geolocalización, manejo de tokens y acceso remoto antes de un despliegue. No adjuntar datos personales en issues, PR, capturas ni logs.

## 7. Versiones y despliegue

Usar etiquetas `v0.x.y` para hitos utilizables y registrar en release notes funcionalidades, migraciones, versión upstream fijada, limitaciones y pasos de actualización o reversión. Una etiqueta no implica publicación pública ni despliegue.

El despliegue privado corresponde a la fase 5: elegir infraestructura con persistencia y HTTPS verificados, probar backup/restauración e instalación de la PWA en celular. La creación de cuentas externas, gastos y publicación de servicios requieren autorización concreta del usuario. Mantener el entorno local reproducible como referencia.
