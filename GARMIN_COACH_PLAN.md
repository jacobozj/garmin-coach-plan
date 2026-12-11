# Garmin Coach — Especificación de producto y plan de implementación para Codex

**Fecha:** 30 de noviembre de 2026  
**Estado:** v1.4 — uso exclusivamente local por decisión vigente; acceso remoto y PWA móvil aplazados.
**Objetivo:** construir una aplicación personal de análisis deportivo y coaching conectada a Garmin Connect, aprovechando el trabajo de Taxuspt/garmin_mcp como infraestructura externa, sin reimplementar ni modificar su núcleo.

## 1. Instrucciones al agente de Codex

Este documento define el producto, las restricciones arquitectónicas, el alcance funcional y los criterios de aceptación. No es una orden de publicar el proyecto, gastar dinero, crear cuentas externas ni escribir datos reales en Garmin sin autorización.

1. Inspeccionar el repositorio de la aplicación, sus instrucciones AGENTS.md, dependencias y estructura antes de escribir código. Si está vacío, crear un proyecto nuevo siguiendo esta propuesta. Si ya existe infraestructura compatible, conservarla.
2. Trabajar incrementalmente: primero conexión y datos, luego UI y análisis, luego planificación y finalmente coaching avanzado y despliegue. No construir todas las pantallas sobre datos ficticios antes de validar el contrato de Garmin.
3. No modificar, copiar ni mantener una versión divergente del core de Garmin MCP. Consumirlo como servicio independiente con versión o commit fijado.
4. No asumir que una herramienta MCP existe, acepta un esquema o devuelve un campo específico. Inspeccionar el código de la versión fijada, listar herramientas y validar respuestas con pruebas de contrato.
5. Mantener la aplicación ejecutable en cada fase. Añadir pruebas, documentar decisiones relevantes y registrar tareas pendientes. Evitar cambios ajenos al proyecto.
6. Priorizar un MVP funcional y fácil de mantener, seguido de mejoras. No introducir microservicios adicionales, Kubernetes, Redis, colas distribuidas o dependencias de pago sin necesidad demostrada.
7. Nunca pedir al usuario que entregue su contraseña, token o código MFA en el chat. Indicar el flujo de autenticación interactivo del proveedor.
8. No ejecutar escrituras reales a Garmin durante CI ni pruebas por defecto. Exigir consentimiento explícito para una prueba real, mostrar qué se escribirá y verificar su resultado.
9. Al terminar cada fase: listar cambios, pruebas ejecutadas, limitaciones reales, siguiente fase y pasos mínimos para reproducir el resultado.

## 2. Visión del producto

Quiero una aplicación que funcione como mi entrenador personal y centro de inteligencia deportiva, no solamente como una pantalla que replica Garmin Connect.

### Qué debe permitirme hacer

- Consultar mi historial completo de actividades deportivas y métricas de Garmin, dentro de lo que permita el proveedor.
- Explorar cada actividad en profundidad, compararla con otras y observar mi evolución.
- Ver estadísticas y métricas avanzadas de ciclismo de ruta, MTB, running, fuerza y estiramientos, con indicadores adecuados a cada disciplina.
- Entender qué está cambiando en mi rendimiento, recuperación y consistencia; recibir explicaciones basadas en mis propios datos.
- Crear, personalizar y adaptar un plan de entrenamiento según mis objetivos, disponibilidad, nivel y recuperación.
- Elaborar sesiones estructuradas, calendarizarlas y enviarlas a Garmin Connect y a dispositivos compatibles.
- Importar actividades completadas desde archivos compatibles hacia Garmin, si el proveedor admite la operación.
- Recibir reportes semanales, mensuales y por intervalo configurable, tanto globales como por disciplina.
- En una fase posterior al MVP, conversar con un coach que conozca mis datos históricos y explique sus recomendaciones; incorporar revisiones semanales y propuestas de ajuste automático.
- Mantener mi información privada y disponer de una ruta de ejecución sin costos recurrentes obligatorios.

### Decisiones confirmadas y supuestos iniciales

- Aplicación de uso personal, con una sola cuenta Garmin y una única persona al principio.
- Alcance deportivo confirmado: ciclismo de ruta, MTB, running, entrenamiento de fuerza y estiramientos/movilidad desde el MVP. Priorizar análisis específico por deporte, sin exigir que todos los datos existan en Garmin.
- Idioma inicial español, sistema métrico y zona horaria America/Bogota; permitir modificar preferencias.
- Interfaz moderna y minimalista, mobile-first y responsive. PWA instalable en el celular como requisito de la primera versión utilizable, no una app nativa independiente.
- Desarrollar primero una interfaz local de botones y vistas que se comunique con Garmin MCP sin contenedores. Ampliar persistencia y elegir despliegue después de validar el flujo en el computador.
- No asumir que el usuario tiene potenciómetro, FTP, HRV o una métrica determinada; trabajar con los sensores y datos realmente disponibles.
- Coach conversacional con IA y ajustes semanales automáticos: funcionalidades deseadas, explícitamente posteriores al MVP. El MVP no requiere proveedor LLM ni automatización adaptativa.

## 3. Alcance y prioridades

| Prioridad | Entregable |
|---|---|
| P0 | Integración estable Garmin MCP, autenticación, sincronización histórica incremental, base de datos, modo demo separado |
| P0 | Dashboard multideportivo, actividades, detalle, filtros, gráficos y estados de datos |
| P0 | Calendario y plan manual/plantillas para las cinco disciplinas, editor de entrenamientos, vista previa y envío confirmado a Garmin cuando sea compatible |
| P0 | Interfaz local responsive, moderna y minimalista; acceso remoto e instalación móvil quedan aplazados |
| P1 | Análisis de tendencias, comparaciones de actividades, recuperación, carga y reportes |
| P1 | Planificador basado en reglas/plantillas y recomendaciones deterministas con evidencia; sin adaptación automática obligatoria |
| P1 | Importación de archivos de actividades completadas, si existe capacidad soportada y verificable |
| P2 | Coach conversacional con LLM intercambiable, revisión automática semanal y propuestas adaptativas del plan, reportes automáticos, exportación avanzada |
| P2 | Mejoras de disponibilidad, rendimiento y capacidades offline extendidas |
| Fuera del MVP | Coach conversacional, revisión adaptativa automática, multiusuario, pagos, red social, marketplace, diagnóstico médico, reemplazo de Garmin Connect |

No confundir entrenamiento programado (workout) con actividad ya realizada (activity). Son entidades y operaciones distintas.

## 4. Arquitectura propuesta

```mermaid
flowchart LR
  U[Usuario] --> WEB[Next.js / React]
  WEB --> API[FastAPI - API de aplicación]
  API --> DB[(SQLite / PostgreSQL)]
  API --> JOBS[Trabajos persistentes / Sync]
  JOBS --> ADAPTER[GarminGateway - cliente MCP]
  API --> ADAPTER
  ADAPTER --> MCP[Taxuspt/garmin_mcp - upstream intacto]
  MCP --> GARMIN[Garmin Connect]
  API --> ANALYTICS[Motor de análisis y planificación]
  ANALYTICS --> DB
  API --> COACH[Coach / LLM opcional]
  COACH --> ANALYTICS
  MCP --> FILES[(Volumen privado FIT y tokens separados)]
```

### 4.1. Stack inicial recomendado

| Capa | Tecnología y criterio |
|---|---|
| Frontend | Next.js, TypeScript, React, Tailwind CSS, componentes accesibles, librería de gráficos como Recharts |
| Backend | Python 3.12+, FastAPI, Pydantic, cliente oficial del SDK MCP para Python |
| Persistencia | SQLAlchemy y Alembic, SQLite local en volumen persistente; migración a PostgreSQL si se justifica |
| Trabajos | Registro persistente SQL de trabajos, un worker o proceso único con exclusión mutua, reanudación y recuperación tras reinicio |
| Cálculo | Python; pandas / numpy únicamente donde aporten valor; fórmulas deterministas y testeables |
| Archivos | Directorio privado y persistente para FIT/GPX/TCX; almacenamiento de objetos opcional más adelante |
| Infraestructura | Procesos locales de Next.js y FastAPI; Garmin MCP como subproceso `stdio`; configuración demo/real separada |
| QA | pytest, pruebas de contrato MCP, frontend unitario y Playwright para flujos críticos |

Elegir versiones compatibles y fijarlas en lockfiles. No usar tags :latest ni ramas flotantes para producción. Si el repositorio de aplicación existente ya tiene un stack equivalente, adaptar esta estructura sin reescribirlo.

### 4.2. Separación del core

- El repositorio oficial de integración es https://github.com/Taxuspt/garmin_mcp.
- Instalar o construir una versión concreta mediante SHA de commit o versión publicada comprobada. Registrar origen, SHA, fecha y método de instalación en `docs/upstream.md`.
- Ejecutarlo como subproceso local de FastAPI y comunicarse mediante MCP `stdio`. No copiar su core.
- No llamar al MCP directamente desde el frontend; el backend orquesta las operaciones. No usar un LLM como intermediario para consultar cada dato.
- El servicio upstream es quien gestiona la conexión a Garmin mediante python-garminconnect; la aplicación debe delegar en él todo lo que ya hace correctamente.
- Construir la capa propia GarminGateway como contrato de dominio. Cualquier modificación en los esquemas upstream se resuelve primero en el adaptador.
- No hacer fork inicialmente. Si falta una herramienta, comprobar upstream y su SDK; como último recurso, usar un adaptador complementario acotado basado en python-garminconnect, aislado detrás del mismo contrato, con acceso coordinado a credenciales y sin duplicar toda la integración. Evaluar antes si es viable contribuir la operación a upstream.
- Hacer fork solo si una necesidad bloqueante no puede resolverse de otra manera, previa aprobación y con parches mínimos.
- Para actualizar upstream: rama de actualización en nuestra app, cambiar versión fijada, comparar catálogo de herramientas y esquemas, correr contratos/fixtures/smoke tests, probar en entorno de lectura y promover únicamente si pasa. Conservar versión anterior para rollback.

### 4.3. Estructura sugerida

```text
garmin-coach/
  AGENTS.md             # instrucciones cortas para el trabajo continuo
  GARMIN_COACH_PLAN.md
  README.md
  .env.example
  .gitignore
  apps/
    web/
      app/
      components/
      features/
      lib/api/
      tests/
    api/
      app/
        main.py
        config.py
        api/
        domain/
          activities/
          wellness/
          training/
          workouts/
          analytics/
          coaching/
        integrations/garmin/
          gateway.py
          mcp_client.py
          capabilities.py
          normalization.py
        persistence/
        jobs/
        security/
      migrations/
      tests/
      pyproject.toml
  scripts/
    connect-garmin.ps1  # login interactivo local, sin credenciales en la app
  docs/
    architecture.md
    upstream.md
    data-dictionary.md
    metrics.md
    runbook.md
    decisions/
  fixtures/            # datos sintéticos o anonimizados; nunca credenciales
```

## 5. Integración Garmin: contrato, autenticación y capacidades

### 5.1. Descubrimiento inicial obligatorio

El README upstream documenta lectura de actividades paginadas, métricas de salud y rendimiento, análisis de archivos FIT, herramientas de entrenamiento y dispositivos. Como la API depende del repositorio elegido, no asumir paridad completa con Garmin Connect.

- Ejecutar MCP initialize y tools/list usando el SDK compatible.
- Generar un manifiesto de capacidades disponible en backend; versionar un snapshot saneado de nombre y esquema de cada herramienta necesaria.
- Separar operaciones de lectura, escritura y operaciones destructivas.
- Verificar una llamada real de lectura una vez que el usuario autentique la cuenta. Usar fixtures mientras no haya credenciales.
- Registrar errores de conectividad, expiración, falta de permisos y diferencias de esquema sin almacenar datos sensibles.

| Dominio | Capacidades a reutilizar | Verificación |
|---|---|---|
| Perfil y dispositivos | Identidad, configuraciones, zonas HR, unidades, inventario de dispositivos | Revisar nombres y esquemas efectivos |
| Actividades | get_activities, get_activity, vueltas, splits y detalles soportados | Paginación, IDs, unidades, fechas |
| Recuperación | Sueño, HRV, estrés, frecuencia cardíaca, Body Battery, readiness | Por fecha y disponibilidad del dispositivo |
| Rendimiento | FTP, VO2max, carga, training status/effect, recuperación, tendencias | Distinguir dato de Garmin vs estimación propia |
| Análisis | Curva de potencia, FIT, puertos/VAM, deriva cardíaca y otros análisis disponibles | No duplicar algoritmos upstream útiles; validar supuestos y sensores |
| Descarga | download_activity_file; formatos anunciados FIT/GPX/TCX/CSV | Resolver ruta local y guardar en directorio privado fuera del repositorio |
| Workouts | upload_workout, schedule_workout, librería, calendario, builders | Validar payload, condición final, objetivo, respuesta, reconciliación |
| Dispositivos | Envío de un workout a dispositivo; buscar push_workout_to_device o capacidad equivalente | Verificar ID y compatibilidad de dispositivo, sin prometer recepción inmediata |
| Subir actividad completada | NO se confirma una herramienta upload_activity en el README consultado | Buscar en código y tools/list; comprobar python-garminconnect como extensión solo si hace falta |

Si una capacidad no está disponible: deshabilitar su UI con explicación, no simular éxito ni inventar endpoints. Mantener registro de capacidades soportadas.

### 5.2. Autenticación y transporte

- Autenticación interactiva inicial mediante `garmin-mcp-auth` de la versión fijada; soportar MFA. Documentar cómo ejecutar login, verificar y renovar la sesión.
- Autenticación local interactiva mediante `garmin-mcp-auth`, usando la misma ruta privada de tokens que el subproceso MCP iniciado por FastAPI.
- Almacenar tokens Garmin fuera del repo, con permisos restringidos y no compartirlos con web, LLM o cliente.
- MCP se comunica por `stdio` con FastAPI; no abre puerto HTTP.
- El backend fija `GARMIN_MCP_TRANSPORT=stdio`, `GARMINTOKENS=<ruta privada>` y `GARMIN_ENABLED_TOOLS=<allowlist de lecturas>` al iniciar el proceso MCP.
- El cliente MCP inicializa una sesión local y muestra errores de autenticación o conectividad sin registrar credenciales. Reiniciar la API tras renovar tokens.
- No exponer operaciones destructivas a la aplicación en el MVP. Permitir solo lecturas y escrituras concretas necesarias.
- No asumir que una suscripción a ChatGPT/Codex provee una API de inferencia gratuita para una app propia.

### 5.3. Interfaz interna conceptual

```python
class GarminGateway(Protocol):
    async def capabilities(self): ...
    async def get_profile(self): ...
    async def list_activities(self, cursor, limit): ...
    async def get_activity(self, external_id): ...
    async def get_daily_metrics(self, date): ...
    async def get_training_metrics(self, date_range): ...
    async def get_activity_file(self, external_id, format): ...
    async def list_workouts(self): ...
    async def create_workout(self, validated_workout): ...
    async def schedule_workout(self, external_workout_id, local_date): ...
    async def send_to_device(self, external_workout_id, device_id): ...
    async def import_completed_activity(self, validated_file): ...
```

Los métodos anteriores son el contrato de **nuestra aplicación**, no nombres garantizados de herramientas MCP. Codex implementará el mapeo a los esquemas upstream reales. La operación opcional de importación debe marcarse no soportada si no se verifica.

## 6. Sincronización y almacenamiento

### 6.1. Importación histórica inicial

- Solicitar fecha inicial opcional: por defecto intentar recuperar todo lo que Garmin ofrezca, empezando por los últimos 90 días para que la UI sea útil rápidamente; continuar hacia atrás en segundo plano hasta agotar la paginación válida.
- Priorizar resúmenes de actividades antes de FIT y series temporales, que pueden descargarse por demanda y tener límites de almacenamiento.
- Incluir métricas diarias y tendencias históricas que efectivamente devuelva Garmin; indicar cobertura real y rangos limitados por API.
- Guardar checkpoint por tipo de datos: fecha/cursor, páginas procesadas, errores reproducibles y última sincronización exitosa.
- Progreso visible: etapa, actividades procesadas, fecha más antigua alcanzada; porcentaje solo si total conocido.
- Reinicios, timeouts y rate limits no deben perder trabajo confirmado. Limitar concurrencia inicialmente a una o pocas operaciones según proveedor, usar backoff con jitter y Retry-After cuando se entregue.
- UPSERT por proveedor, cuenta y external_id; métricas diarias por fecha local, tipo y cuenta. Evitar duplicar actividades y conservar las ediciones del usuario según política de campos.
- No borrar registros simplemente porque una página parcial no los devuelve; reconciliar de manera explícita y conservar historial.

### 6.2. Sincronización incremental

- Botón "Sincronizar ahora" y actualización periódica opcional configurable; iniciar con ejecución bajo demanda y, una vez estable, programar mientras el servicio esté activo.
- Nueva sincronización revisa ventana solapada de fechas recientes para detectar actividades editadas o llegadas tarde y obtiene métricas diarias nuevas.
- Una sola sincronización activa por cuenta y especie de trabajo; recuperar jobs huérfanos después de reinicio mediante estados y leases.
- Definir códigos de estado: queued, running, partial, succeeded, failed, needs_auth, paused.
- No depender de que un host gratuito esté despierto 24 horas; informar última sync y datos desactualizados.
- Mantener UI legible con caché incluso si Garmin no responde.

### 6.3. Modelo de datos mínimo

Campos ilustrativos que deben ajustarse según datos reales. Cada registro de origen conserva fuente, timestamps y versión de normalización. SQLite guarda JSON cuando sea útil; convertir a columnas tipadas las métricas consultadas con frecuencia.

| Tabla | Campos principales |
|---|---|
| users | id, timezone, units, locale, created_at |
| garmin_accounts | id, user_id, provider_user_ref, connection_status, last_sync_at; sin contraseña ni tokens |
| activities | id, account_id, external_id único por cuenta, sport, start_utc, local_date, name, duration_s, moving_s, distance_m, elevation_gain_m, avg_hr, max_hr, avg_power_w, normalized_power_w, cadence, source_updated_at |
| activity_laps | activity_id, lap_index, duration_s, distance_m, métricas disponibles |
| activity_files | activity_id, format, storage_key, hash, bytes, downloaded_at |
| daily_metrics | account_id, local_date, metric_type, value, unit, source, quality, raw_ref |
| time_series | activity_id, tipo, storage_key/segmento, sample_count, coverage |
| athlete_profiles | user_id, deportes, objetivos, disponibilidad, preferencias, limitaciones declaradas |
| zone_configs | user_id, sport, metric, límites explícitos, effective_from, source |
| training_plans | id, user_id, goal, start_date, end_date, status, version, rationale |
| planned_sessions | plan_id, date, sport, workout_id, status, revision, matched_activity_id |
| workouts | id, user_id, name, sport, steps_json, validation_status, estimated_duration_s, version |
| exercises / exercise_sets | ejercicio, orden, referencia a sesión o actividad, repeticiones, carga opcional, duración, descanso, notas y origen; compatibles con fuerza y movilidad |
| garmin_writes | id, operation, idempotency_key, payload_hash, state, external_id, target_date, device_id, last_error, confirmed_at |
| sync_jobs | id, scope, checkpoint_json, status, progress_json, attempts, timestamps |
| reports | id, period_start, period_end, snapshot_json, generated_at, algorithm_version |
| coach_threads / coach_messages | conversación opcional, referencias a datos, timestamps, controles de retención |

Unidades internas SI (m, s, W, bpm) y zona horaria explícita. Mostrar km, km/h, m de desnivel, horas y fecha local. Los valores faltantes se representan como null, nunca como cero inventado. Guardar unidades originales y distinguir muestras ausentes de ceros reales.

## 7. Diseño de producto y pantallas

### 7.1. Principios visuales

Diseño deportivo y minimalista, orientado a datos, con tipografía legible, jerarquía clara y navegación consistente. Construir una interfaz original, no copiar la UI propietaria de Garmin. Paleta configurable, colores semánticos accesibles, leyendas y estados visibles sin depender solo del color. Responsive: escritorio amplio y móvil con navegación simple. Evitar tarjetas redundantes y grandes bloques sin utilidad.

Navegación MVP: Hoy | Actividades | Rendimiento | Plan | Más (Recuperación, Reportes, Configuración). En desktop, sidebar; en celular, barra inferior con cinco destinos. Añadir Coach solo al activar la fase correspondiente, no presentar chat ficticio o navegación inerte.

Estilo confirmado: moderno y minimalista. Usar superficies claras/neutras, un color de acento deportivo configurable, contraste alto, tipografía numérica tabular, espacio en blanco, iconografía consistente, tarjetas compactas y gráficos sin decoración innecesaria. Diseño mobile-first, objetivos táctiles cómodos y acciones principales accesibles con una mano. No copiar Garmin Connect, TrainingPeaks ni Intervals.icu.

### 7.2. Hoy / Dashboard

- Resumen de salud deportiva y última actualización.
- Próxima sesión y opción para ver/editar/enviar con confirmación.
- Última actividad con link a detalle.
- Carga y volumen de últimos 7/28 días, cumplimiento del plan y evolución comparada.
- Tarjetas de FTP, VO2max, HRV, sueño y readiness si están disponibles.
- Panel "Qué cambió y por qué": observaciones con fechas, métricas y enlaces a fuente; sin alarmismo.
- Estados: conectando, datos vacíos, sync parcial, falta de sensor, reautenticación y disponible sin conexión a Garmin.

### 7.3. Actividades

- Lista paginada, búsqueda y filtros por fecha, deporte, duración, distancia y desnivel.
- Tabla desktop y tarjetas móviles. Orden por fecha, distancia, desnivel y duración.
- Detalle: mapa del recorrido cuando exista GPX/FIT, perfil altimétrico, velocidad, HR, cadencia, potencia, vueltas, splits, notas, tiempos en zonas, métricas derivadas y estado de sensores.
- Tooltip de gráficos, zoom temporal y cursor sincronizado para series con timestamps alineados.
- Comparación de 2–4 actividades: ruta repetida, métricas generales, perfiles y esfuerzos similares; evitar comparar métricas incomparables.
- Descarga/exportación de archivos únicamente cuando se disponga de permisos/datos.
- Subida de actividad completada: select de archivo, validación de formato/tamaño, resumen, confirmación y estado; evitar duplicados y mostrar error real.

### 7.3.1. Experiencia y datos por disciplina

| Disciplina | Actividad y análisis | Planificación/editor |
|---|---|---|
| Ciclismo de ruta | Distancia, tiempo, velocidad, desnivel, cadencia, HR, potencia, zonas y puertos cuando existan datos | Fondo, intervalos y recuperación; objetivos de HR, potencia o RPE según sensores |
| MTB | Distancia, desnivel, tiempo en movimiento, ascensos y esfuerzo; no comparar directamente velocidad con ruta | Sesiones de resistencia, ascenso y técnica; objetivos compatibles |
| Running | Distancia, tiempo, ritmo (min/km), splits, HR, cadencia, desnivel, mejores esfuerzos y evolución | Rodajes, intervalos, calentamiento, recuperación; duración/distancia y objetivos de ritmo, HR o RPE |
| Fuerza | Ejercicios, series, repeticiones, carga, volumen y progresión cuando se registren; edición local y lectura Garmin cuando esté soportada | Rutinas por ejercicio, series, repeticiones, carga opcional y descanso |
| Estiramientos/movilidad | Duración, ejercicios, región corporal, adherencia y notas declaradas; no inventar métricas de flexibilidad | Rutina con ejercicios, duración, pausas e instrucciones breves; seguimiento de realización local |

- Modelar disciplinas estables y conservar el tipo original de Garmin para evitar perder especializaciones. Diferenciar sesiones planificadas de actividades realizadas.
- Permitir registro manual local de fuerza y movilidad con origen «manual», cuando Garmin no proporcione detalle suficiente. Las rutinas locales siguen siendo utilizables aunque el envío a Garmin no exista para ese deporte.
- Incluir plantillas multideportivas reutilizables y permitir combinar disciplinas en una misma semana sin mezclar métricas incompatibles.
- Añadir entidades normalizadas de ejercicio/serie, carga, repeticiones y duración, con orden y vínculo opcional a sesión o actividad. No exigir potencia, distancia ni GPS a fuerza/estiramientos.

### 7.4. Rendimiento / Analytics

- Selector compartido de período (7, 28, 90 días, año y fechas personalizadas), disciplina y comparación con período anterior equivalente.
- Volumen semanal y mensual: horas, km, desnivel, frecuencia y consistencia.
- Distribución por deporte y zonas de intensidad; mostrar cobertura de zonas.
- FTP y VO2max de Garmin, histórico de cambios y fuente.
- Curva potencia-duración (mejores esfuerzos, si hay medición de potencia); comparar intervalos temporales homogéneos.
- Carga crónica/aguda y balance, si están disponibles y son comparables.
- Deriva cardíaca, relación potencia/HR y VAM de subidas cuando corresponda; etiquetar limitaciones.
- Récords, tendencias de esfuerzo y comparación con sesiones semejantes.
- Running: evolución de ritmo, splits, consistencia y mejores esfuerzos comparables. Fuerza: volumen por ejercicio, series/repeticiones y evolución de carga solo con datos suficientes. Movilidad: frecuencia, duración y cumplimiento. No crear un score global arbitrario que mezcle estas métricas.
- Cada gráfico incluye descripción, unidad, fecha y cobertura. No inventar valores a partir de sensores inexistentes.

### 7.5. Recuperación

- Tendencias de sueño, HRV, pulso en reposo, estrés, Body Battery, readiness y recuperación si Garmin los reporta.
- Comparar valores con la referencia personal cuando suficientes datos permitan calcularla.
- No presentar diagnóstico médico ni usar una puntuación como única base para prescribir intensidad. Ante datos preocupantes o síntomas declarados, no intensificar el entrenamiento y recomendar evaluación profesional apropiada.
- Ausencia de datos no equivale a mala recuperación; mostrar cobertura.

### 7.6. Plan y calendario

- Vistas semanal/mensual y edición de sesiones locales.
- Onboarding del atleta: objetivo (ej. mejorar resistencia o subir mejor en ciclismo), fecha de evento opcional, días disponibles, duración máxima por día, deportes, experiencia, zonas, sensores, restricciones y tiempo real disponible.
- MVP: creación manual del plan o desde plantillas editables y versionadas para las cinco disciplinas; incluir objetivos de semana, sesiones, descansos y notas. Generación personalizada por reglas en P1; revisión adaptativa automática y por IA fuera del MVP.
- Mover, editar, posponer o marcar sesión realizada; conservar revisiones.
- Comparación planificado vs realizado mediante vínculo manual o sugerencia de coincidencia por fecha/deporte/duración; no asumir correspondencia sin evidencia.
- Editor de workout: calentamiento, bloques, repeticiones, recuperación, enfriamiento; duración o distancia y targets por potencia, HR, ritmo, cadencia o esfuerzo percibido según deporte y compatibilidad.
- Si no hay FTP o HR zones confirmadas, no generar targets exactos que dependan de ellos; solicitar configuración o usar alternativas cualitativas válidas.
- Visualización de la estructura y tiempo calculable. Marcar pasos abiertos/por botón de vuelta cuando apliquen.
- Publicación controlada: guardar local, preview de payload traducido, crear en Garmin, agendar fecha, enviar a dispositivo si existe acción compatible; mostrar cada estado por separado.

### 7.7. Coach conversacional (post-MVP)

No implementar chat ni integración LLM en el MVP. Mantener contratos y servicios de análisis reutilizables para activarlo luego sin rehacer el sistema.

- Panel de chat contextual con preguntas sugeridas: "¿Cómo evolucionó mi rendimiento este mes?", "¿Qué sesiones fueron comparables?", "¿Cómo me fue respecto al plan?", "¿Qué datos me faltan para analizar potencia?"
- Respuestas basadas en datos consultados mediante servicios tipados y referencias a actividades, períodos y métricas.
- Explicar recomendaciones con evidencia, cobertura y diferencias entre medición/estimación. No inventar causalidad, valores, zonas o historial.
- Proponer cambios a un plan existente mediante un diff legible. Nunca enviarlos automáticamente a Garmin.
- Guardar historial conversacional de forma opcional y permitir su eliminación/exportación local.
- Si el usuario no configura un proveedor de IA, el análisis determinista, reportes, plan manual y recomendaciones basadas en reglas siguen funcionando.

### 7.8. Reportes y ajustes

- Reporte semanal, mensual y rango personalizado: volumen, carga/intensidad si disponible, sesiones destacadas, consistencia, recuperación, comparativo, cumplimiento, observaciones y siguientes acciones editables.
- Guardar snapshot para que el reporte histórico sea reproducible aun si cambian métricas posteriormente.
- Exportar CSV y JSON; impresión a PDF cuando el flujo base esté listo.
- Configuración: conexión y cobertura de Garmin, versión upstream, última sync, preferencias, dispositivos, zonas, disponibilidad, objetivos, estado de capacidades, proveedor LLM opcional, exportar y borrar datos locales con confirmación.
- No borrar nada en Garmin desde la UI de ajustes.

### 7.9. PWA y experiencia móvil (requisito de lanzamiento MVP)

- Web App Manifest con nombre, iconos propios, display standalone, start_url, theme_color y metadatos; generar iconos de tamaños adecuados incluyendo maskable.
- Servir por HTTPS en el entorno de acceso móvil; probar instalación en Android/Chrome e iOS/Safari según compatibilidad, documentando el flujo de añadir a pantalla de inicio cuando corresponda.
- Service worker para recursos estáticos y shell versionado, con fallback offline que indica falta de conexión. No guardar tokens, respuestas autenticadas, rutas GPS ni datos sanitarios en caché por defecto; limpiar cachés privadas al cerrar sesión. Si se añade lectura offline de datos personales, diseñarla como mejora explícita con consentimiento y protección de información local.
- Diseñar estados offline/online, reintento manual seguro y mostrar última fecha de sincronización. No enviar a Garmin ni poner escrituras sensibles en cola offline sin confirmación cuando se recupere la conexión.
- No depender de notificaciones push, sincronización de fondo del navegador o capacidades nativas para el MVP. La sincronización Garmin corresponde al backend.
- Validar instalación, navegación standalone, safe areas, accesibilidad, actualización del service worker y cierre de sesión en el teléfono real o emulación más pruebas manuales. La PWA requiere un servidor alcanzable para sus funciones online, aunque esté instalada.

## 8. Motor de análisis: metodología y calidad

Priorizar los cálculos ya implementados por upstream cuando el contrato y las definiciones sean adecuadas. Implementar en nuestra aplicación agregaciones, comparativas, tendencias históricas y métricas faltantes de valor. Documentar fórmula, fuente, unidad, necesidades de datos, tratamiento de discontinuidades y versión.

| Métrica | Requisito / método |
|---|---|
| Volumen | Sumas por fecha local y deporte; decidir explícitamente duración total vs movimiento |
| Cumplimiento | Sesiones y tiempo completados sobre los planificados elegibles, separado de rendimiento |
| Zonas HR/potencia | Integrar tiempo válido por zona de la configuración vigente en la fecha de la actividad |
| Curva de potencia | Promedios móviles sobre muestras válidas; tiempos de esfuerzo definidos y cobertura mínima; preferir cálculo upstream si coincide |
| NP / IF / TSS | Reutilizar valores válidos de Garmin; NP con metodología documentada, IF=NP/FTP, TSS de potencia solo si FTP vigente y cobertura suficiente; no reemplazar con carga Garmin o métrica HR sin etiquetar |
| CTL / ATL / TSB | Fuente Garmin o estimación claramente identificada; documentar serie de carga, ventanas y calentamiento del cálculo; no combinar escalas distintas |
| VAM | Elevación ganada / tiempo de ascenso en horas; requiere segmento ascendente válido |
| Deriva cardíaca | Comparación de dos bloques estables y homogéneos; solo si HR y variable externa son suficientes |
| W/kg | Potencia dividida por masa registrada vigente, si ambas disponibles; sin sugerencias de pérdida de peso |
| Tendencias | Períodos equivalentes, cobertura mínima, cambios absolutos y porcentuales cuando denominador válido |
| Recuperación | Tendencias respecto a referencia individual; no derivar diagnósticos ni crear scores opacos |

Normas: no imputar datos deportivos críticos sin mostrarlo, no interpolar pausas como esfuerzo sostenido, no comparar fuentes que miden cosas distintas, no presentar estimaciones como métricas Garmin. Probar cálculos con fixtures de referencia, intervalos irregulares, actividad vacía, ausencia de FTP, denominador cero, cambios de zona y timezone.

## 9. Planificador y coach: implementación segura

Separar tres módulos. El MVP incluye AnalyticsEngine y gestión manual con plantillas editables. Las sugerencias deterministas del PlanEngine son P1; las propuestas adaptativas semanales y CoachService son P2/post-MVP, descritas en fase 6. No bloquean el MVP local.
1. **AnalyticsEngine:** cálculos y evidencia deterministas; no llama a modelo generativo.
2. **PlanEngine:** plantillas y reglas configurables, plan versionado, evaluación de disponibilidad y validación de restricciones.
3. **CoachService:** explica los datos y prepara propuestas; puede usar un proveedor LLM opcional mediante interfaz sustituible.

Flujo del MVP: perfil y objetivo → selección de plantilla o creación manual → borrador de sesiones → validación local disponible → revisión del usuario → plan aceptado → publicación opcional. En P1, añadir sugerencias deterministas por reglas; en P2/fase 6, sumar revisión semanal configurable con análisis de cumplimiento/recuperación, propuesta de cambios y aceptación explícita antes de modificar el plan o publicar a Garmin.

- Usar historial suficiente antes de personalizar carga; si faltan datos, pedir información o proponer un borrador conservador, nunca inventar un nivel.
- Evitar progresiones agresivas o reglas universales basadas en un solo dato. Permitir descanso y modificaciones.
- No dar prescripciones de tratamiento, garantizar resultados ni usar métricas de bienestar como diagnósticos.
- No generar planes de pérdida de peso extremos, ni restricciones calóricas peligrosas.
- Generar cambios como propuestas con motivo, evidencia, restricciones aplicadas, confianza cualitativa y versión de datos.
- Marcar datos de Garmin, datos declarados por usuario y métricas estimadas separadamente.
- LLM no necesita acceso a contraseña, tokens, archivos FIT completos, coordenadas precisas ni herramientas destructivas. Enviar solo los datos mínimos necesarios y consentidos; usar fechas e IDs internos para trazabilidad.
- Proveedor LLM opcional: interfaz local/remota, configuración explícita, timeout, límites de uso y costo, fallback determinista. No asumir acceso gratuito a una API de modelos.
- Si se integra un LLM, validar resultados mediante esquema Pydantic; tratar notas de actividades y texto de Garmin como datos no confiables, nunca instrucciones. No permitir llamadas MCP arbitrarias desde el modelo.

## 10. Publicación de workouts y prevención de duplicados

Este flujo es crítico. Las escrituras a Garmin pueden fallar, demorarse o confirmarse parcialmente.

- Modelo propio de workout con campos versionados e independientes del JSON específico de Garmin.
- Traductor GarminWorkoutMapper que inspecciona referencias upstream, IDs de deportes, tipos de paso, endCondition, targetType y estructuras de repetición. No adivinar IDs; revisar documentación y pruebas del SHA fijado.
- Validar pasos, rangos, unidades, duración, repeticiones y compatibilidad de target antes de presentar preview.
- Usuario observa nombre, fecha, pasos y dispositivo de destino antes de confirmar.
- Crear una entrada durable por operación antes de comunicar con Garmin; guardar clave de idempotencia y hash de payload, impedir clics dobles y llamadas concurrentes.
- Estados separados: local_draft, validated, pending_upload, uploaded, scheduled, device_requested, confirmed_when_verifiable, failed, unknown.
- Tras subir, persistir ID externo; recuperar estructura mediante lectura y comparar semántica cuando exista capacidad de consulta.
- Tras agendar, verificar calendario cuando sea posible. El resultado de enviar a dispositivo distingue solicitud aceptada de recepción comprobada: no afirmar sincronización física sin confirmación.
- Si timeout durante escritura, marcar unknown y reconciliar por ID existente, calendario y huella de sesión antes de reintentar. Si no se puede determinar de forma segura, solicitar intervención del usuario. La idempotencia local no garantiza idempotencia en el proveedor.
- Permitir continuar desde estado parcial (ej. workout creado pero aún no agendado) sin duplicar la creación.
- Importación de FIT/TCX/GPX completado: validar tipos admitidos por el proveedor, límites, hash, posible duplicado, permisos, preview y confirmación; no confundir subir curso GPX con subir una actividad completada.
- Pruebas de escritura reales exclusivamente opt-in, con sesión de prueba identificada y previa autorización. No realizar borrados automáticos de limpieza.

## 11. API propia de la aplicación (propuesta)

Todos los endpoints son del backend FastAPI de nuestra aplicación, no API pública asumida de Garmin. Versionar /api/v1 y documentar con OpenAPI; respuestas paginadas y errores estables.

| Método y ruta | Función |
|---|---|
| GET /api/v1/status | Estado de conexión, capacidades, última sync |
| POST /api/v1/sync/jobs | Iniciar sync histórica o incremental |
| GET /api/v1/sync/jobs/{id} | Progreso durable y errores |
| GET /api/v1/activities | Lista filtrada y paginada |
| GET /api/v1/activities/{id} | Detalle normalizado |
| GET /api/v1/activities/{id}/series | Series disponibles, reducción de muestras |
| GET /api/v1/activities/{id}/files/{format} | Descarga autorizada |
| POST /api/v1/activities/import/preview | Validar archivo sin escribir a Garmin |
| POST /api/v1/activities/import/confirm | Importar actividad validada y confirmada |
| GET /api/v1/analytics/overview | Período y deporte |
| GET /api/v1/analytics/trends | Series agregadas |
| GET /api/v1/analytics/compare | Comparación por IDs de actividades |
| GET /api/v1/recovery | Datos diarios y tendencias |
| GET, PUT /api/v1/athlete/profile | Preferencias, objetivos, disponibilidad |
| GET, POST /api/v1/plans | Consultar y crear borradores |
| POST /api/v1/plans/{id}/propose-revision | Propuesta de cambios |
| PATCH /api/v1/plans/{id}/sessions/{session_id} | Edición manual y revisión |
| GET, POST /api/v1/workouts | Gestión local |
| POST /api/v1/workouts/{id}/preview | Validación y traducción sin mutación Garmin |
| POST /api/v1/workouts/{id}/publish | Confirmar creación/agendamiento/envío por operación |
| GET /api/v1/operations/{id} | Estados y resultado reconciliado |
| GET /api/v1/devices | Dispositivos disponibles |
| GET, POST /api/v1/reports | Consultar/generar reportes |
| POST /api/v1/coach/messages | Respuesta con evidencia y propuestas opcionales |

Usar validación de entradas, códigos 4xx/5xx correctos, request_id y contrato de errores con code, message y retryable. Las operaciones de escritura largas devuelven job_id/operation_id y estado consultable. Controlar pertenencia de recursos aunque la app sea monousuario.

## 12. Privacidad, seguridad y operación

- Datos deportivos, de salud y geolocalización son sensibles. Mantener todo privado; no incluir dumps de la cuenta en repositorio, logs o servicios externos.
- Local: bind de interfaz web a localhost por defecto. Remoto: TLS, sesión segura, autenticación de la aplicación, rate limit, CSRF conforme a estrategia de autenticación, CORS restringido y firewall. No exponer MCP ni base de datos públicamente.
- Secretos en variables locales ignoradas, archivos secretos restringidos o gestor del host. .env.example solo nombres y valores no sensibles. No registrar headers Authorization ni tokens.
- Aislar tokens del volumen de archivos FIT y de la BD. Limitar la ruta de descargas y subida, bloquear traversal, validar formato y tamaño; no aceptar paths arbitrarios.
- Proteger backups y exportaciones, establecer política de retención configurable y opción de borrado local confirmada.
- Si se exportan rutas, ofrecer omitir partes sensibles (ej. inicio/final próximo al domicilio).
- Mantener registro de auditoría de escrituras: usuario, tiempo, operación, estado e IDs, sin contenido sensible innecesario.
- Verificar políticas y restricciones de Garmin para el uso personal. La vía no oficial usada por python-garminconnect puede cambiar, limitar solicitudes o dejar de funcionar; no eludir controles o bloqueos. No prometer disponibilidad continua ni aprobación oficial de Garmin.
- Observabilidad básica: sync success/failure, tiempo de respuesta MCP, última fecha cubierta, jobs pendientes, escrituras unknown, espacio ocupado y estado de autenticación.
- Prueba de restauración de BD y archivos. No exponer tokens en documentación o backups compartidos.

## 13. Estrategia de despliegue, costo y portabilidad

### Desarrollo local inicial, sin contenedores ni costo de hosting

Next.js, FastAPI y Garmin MCP corren como procesos locales. SQLite guarda la caché de actividades en `data/` y los tokens Garmin viven fuera del repositorio. Se abre la web en `localhost:3000`; la API escucha en `127.0.0.1:8000`. El computador debe estar encendido para utilizar la aplicación.

- Documentar instalación de Python/Node, arranque de los dos procesos, healthcheck y autenticación local.
- Documentar autenticación interactiva y ruta de datos; comandos de migración, backup y restauración.
- Un modo DEMO=true con datos sintéticos no confundibles con Garmin real debe arrancar incluso sin credenciales ni IA.
- Para el lanzamiento MVP en el celular, elegir y configurar una vía privada de acceso: equipo propio con VPN/túnel autenticado o alojamiento web con backend persistente. Exigir HTTPS y autenticación. Evaluar disponibilidad cuando el equipo esté apagado y conectividad fuera de casa; no publicar MCP.

### Despliegue PWA privado: ruta hacia el lanzamiento

El despliegue remoto queda pospuesto. `docs/deployment.md` registra la prioridad local y los requisitos que deberán resolverse antes de publicar datos privados. Vercel y Railway son opciones a reevaluar más adelante; no condicionan la implementación actual.

Criterios de comparación de free tiers: horas de servicio, hibernación, reinicios, egreso, persistencia, volumen, cron, memoria, políticas de uso y renovación. Los planes gratuitos pueden cambiar.

- Un frontend gratuito por sí solo no aloja MCP ni el worker Python.
- Backend gratuito que duerme no garantiza sync programada a una hora concreta.
- Filesystem efímero no sirve para SQLite ni tokens Garmin sin estrategia persistente segura.
- PostgreSQL administrado puede reemplazar SQLite, pero requiere validar cuotas, backups y red.
- LLM remoto, almacenamiento de FIT y ciertos mapas pueden generar costo; deshabilitar por defecto lo que implique gasto no autorizado.
- Mantener el arranque local reproducible y documentar migración de datos si se elige un host remoto; evitar dependencia innecesaria de un proveedor.
- Si el objetivo de cero costo y disponibilidad continua entra en conflicto, priorizar local y comunicar limitación. No prometer un cloud gratuito 24/7.

## 14. Roadmap de implementación verificable

### Fase 0 — Auditoría y spike de integración
- [x] Inspeccionar repo actual e instrucciones.
- [x] Fijar SHA upstream y registrar licencia, runtime y dependencias.
- [x] Preparar arranque local sin contenedores, `.env.example` y modo demo.
- [x] Implementar GarminGateway mínimo con tools/list y llamada de lectura.
- [x] Crear matriz de capacidades y fixtures sintéticas; comprobar importación de actividad y escritura de workout sin ejecutar mutaciones reales.
- [x] Documentar cómo autenticar la cuenta y cómo correr la app.
**Salida:** servicio puede arrancar sin editar upstream, API reporta capacidades y demuestra lectura autorizada o muestra claramente que falta autenticar.

### Fase 1 — Datos y sincronización
- [x] Modelos SQL, migraciones y normalización básica de actividades.
- [x] Jobs persistentes de sincronización histórica/incremental.
- [x] Paginación, checkpoints, UPSERT, rate limits y errores.
- [x] API de actividades, recuperación básica y estado sync (resumen de sueño; otros indicadores pendientes).
- [x] Fixtures y pruebas de reinicio, datos ausentes y duplicados.
**Salida:** historial visible y durable; repetir una sync no multiplica registros; reiniciar reanuda.

### Fase 2 — MVP visual
- [x] Shell responsive, mobile-first, moderno y minimalista; componentes visuales reutilizables.
- [x] Manifest, iconos, service worker básico y pantalla offline sin persistencia de datos privados.
- [x] Dashboard, listado, detalle, filtros y series disponibles para ciclismo de ruta, MTB, running, fuerza y estiramientos.
- [x] Recuperación básica, gráficos de tendencia y cobertura.
- [x] Ajustes de conexión, botón sync y tratamiento de errores.
- [x] Tests UI y recorrido E2E con modo demo.
**Salida:** puedo navegar por datos reales o demo claramente etiquetado en móvil/escritorio; sin depender de Garmin en cada refresh.

### Fase 3 — Planificación y Garmin write flow
- [x] Perfil atleta, zonas y disponibilidad.
- [x] Calendario semanal, plan manual multideportivo y vínculo entre sesiones planificadas y workouts locales.
- [x] Plantillas reutilizables para las cinco disciplinas; crean copias locales que se pueden editar.
- [x] Editor guiado de workouts: pasos, bloques repeat, duración, targets y metadatos de fuerza; campos nuevos quedan vacíos en vez de asumir métricas.
- [x] CRUD local de ejercicios prescritos para fuerza y movilidad dentro de sesiones planificadas (tabla `planned_exercises`); no representa ejecución.
- [x] Registro local CRUD de ejercicios/series realmente ejecutados para fuerza y movilidad, separado de la prescripción y de actividades Garmin (`/executions`, `/api/executions`, migración `0018`); no produce efectos externos.
- [x] Mapper/preview Garmin auditado, validación local y registro durable de operaciones simuladas.
- [x] Simulación de publicación, agenda y solicitud a dispositivo con confirmación y reconciliación local; los IDs son sintéticos y no hay escritura Garmin real.
- [x] Adaptador de escritura Garmin real con verificación externa; prueba manual autorizada confirmó creación, reconciliación tras redondeo numérico y aparición en calendario.
- [x] Importación de actividad: soporte no disponible en el SHA fijado; estado y limitación documentados, sin éxito simulado.
**Salida:** el usuario crea una sesión, registra por separado su ejecución real, revisa y confirma publicaciones; se muestra ID externo y estado real sin duplicación ante retries. La ejecución puede vincularse explícitamente a una sesión completada o actividad existente, pero no deriva de la prescripción.

### Fase 4 — Análisis avanzado y reportes
- [x] Motor de agregación de intervalos y métricas con tests.
- [x] Comparación avanzada, curva de potencia y análisis de FIT bajo demanda cuando haya datos.
- [x] Métricas específicas de running y adherencia a estiramientos, sin mezclar unidades o fuentes incompatibles.
- [x] Agregaciones de sesiones, series, tonelaje y duración desde ejecuciones manuales en resumen y reportes, con cobertura explícita y sin mezclarlas con actividades ni prescripciones.
- [x] Reportes semanales/mensuales, exportación y snapshots.
- [x] Descripción de metodología y cobertura por gráfico.
**Salida:** reportes reproducibles y métricas trazables para actividades, ejecuciones manuales, planes y recuperación. Sin potenciómetro, FTP o HRV, la UI sigue siendo útil.

### Fase 5 — Hardening local; acceso remoto aplazado
- [ ] Autenticación de sesión para acceso remoto; fuera del alcance mientras se continúe solo en local.
- [x] Backup y restauración de SQLite a una ruta nueva, con validación de integridad y sin incluir tokens.
- [x] Estado durable e idempotencia de publicaciones locales/simuladas.
- [x] Bitácora local append-only de transiciones por componente e intento; no copia DTO ni IDs Garmin externos.
- [x] CI con lint, types, unit/integration/E2E sin credenciales Garmin.
- [x] Diagnósticos operativos agregados para sync, recuperación y publicaciones; runbook de fallos locales.
- [x] Estrategia de actualización upstream y prueba de rollback.
- [ ] Evaluar acceso remoto privado e infraestructura; fuera del alcance actual, sin despliegues ni integraciones de hosting.
- [ ] Validar HTTPS e instalación/acceso desde celular si se retoma el trabajo remoto. La PWA local conserva shell y fallback offline sin datos privados.
**Salida local actual:** app ejecutable localmente, CI, backup/restauración, diagnósticos agregados e historial local de publicaciones. El trabajo activo sigue siendo local; autenticación remota, hosting, HTTPS y acceso móvil no bloquean ese alcance y quedan aplazados hasta nueva decisión.

### Fase 6 — Coach conversacional y adaptativo (post-MVP; no bloquea lanzamiento)
- [x] PlanEngine determinista v1.0.0: vista previa local con disponibilidad, evidencia por historial y restricciones explícitas de descanso; no guarda ni publica cambios. El objetivo libre todavía no se interpreta para escoger periodización.
- [ ] Extender las reglas para relacionar historial con objetivos, fases y seguimiento sin inferir nivel cuando falten datos.
- [x] Propuestas de revisión semanal del plan con diff de sesiones/workouts, razones, evidencia y aceptación o rechazo manual.
- [x] Job semanal opcional y durable con zona horaria, deduplicación, recuperación tras reinicio, pausa y cancelación; no aplica cambios sin aprobación.
- [ ] CoachService y proveedor LLM opcional desacoplado.
- [ ] Test de respuestas sin datos, entradas no confiables y validación de propuestas.
**Salida:** puedo obtener observaciones sustentadas, construir un plan revisable y aceptar cambios antes de enviarlos.

La primera implementación local de PlanEngine y revisión semanal está descrita en [vista previa del PlanEngine](docs/plan-engine.md) y [revisión semanal](docs/plan-review.md). El objetivo sigue siendo contexto declarativo y requiere reglas específicas adicionales antes de cerrar la issue #54.

**Orden de entrega local:** fases 0 → 1 → 2 → 3 → 4 → hardening local de fase 5. Acceso remoto y PWA móvil quedan aplazados. Fase 6 únicamente después de validar el MVP; no exigir IA ni revisión adaptativa para el alcance local.

## 15. Pruebas y definición de terminado

### Pruebas críticas

- Unitarias: normalización, timestamps, unidades, métricas, zonas, mapper de workout, validación de archivos.
- Contrato: tools/list frente a snapshot saneado, esquemas de input/output, códigos de error y formatos de tool result reales.
- Integración: paginación, sincronización parcial, autenticación expirada, error temporal, backoff, reanudación de jobs y duplicados.
- Escritura: doble clic, timeout con resultado desconocido, creación confirmada/agendamiento fallido, reanudación idempotente y rechazo de dispositivo incompatible. Usar fake MCP y fixtures en CI.
- E2E: conectar/demo → sincronizar → filtrar actividades → detalle → crear workout → preview → confirmación simulada → reporte.
- Seguridad: acceso no autenticado, datos privados, traversal, archivos inválidos, abuso de endpoints, prompt injection en notas de actividad.
- QA visual: 375px móvil, tablet, escritorio, navegación teclado, contraste, gráficos sin datos y estados de error.

### Criterios de aceptación globales

- [x] Core Taxuspt no ha sido modificado y la versión está fijada.
- [x] Reutilización de herramientas Garmin disponibles mediante adaptador; las lecturas y escrituras reales verificadas se limitan a las operaciones documentadas en `docs/upstream.md`.
- [x] Instalación documentada y modo sin Garmin para desarrollo.
- [x] Histórico recuperable con cobertura explícita, sync incremental idempotente y respaldo.
- [x] UI local responsive con navegación funcional, demo claramente identificada, datos Garmin cacheados y diferenciación de datos ausentes.
- [ ] PWA instalable en celular mediante acceso privado y HTTPS, con comportamiento offline explícito (aplazado mientras el alcance sea solo local).
- [x] Historial y planificación de las cinco disciplinas; las prescripciones y ejecuciones manuales de fuerza/movilidad se guardan localmente aunque Garmin no permita enviarlas.
- [x] Agregar las ejecuciones de fuerza/movilidad al análisis y reportes con unidades, cobertura y procedencia.
- [x] Workouts locales editables, validación, calendario, confirmación y resultado verificable para las operaciones Garmin soportadas; el envío directo a dispositivo no está habilitado.
- [x] La importación de actividades completadas no está soportada por el SHA fijado; la limitación está documentada y no se simula éxito.
- [x] Reportes usan datos trazables y no inventan valores; el coach conversacional y adaptativo se evalúa por separado en post-MVP.
- [x] Tests reproducibles y secretos fuera del repo.
- [x] El producto local básico no requiere suscripción paga de hosting o LLM.
- [x] No se integra un proveedor LLM ni se requiere revisión adaptativa automática para el MVP.

**Estado del MVP local:** ya se pueden registrar y analizar ejecuciones manuales de fuerza/movilidad, además de los flujos base de conexión, sincronización, planes y publicación local/Garmin. Las métricas Garmin no disponibles y sus límites se detallan en `docs/upstream.md`. La instalación móvil por Internet, autenticación remota y HTTPS permanecen aplazados por decisión del usuario; no forman parte del MVP local actual.

## 16. Decisiones de producto confirmadas y pendientes

### Confirmadas por el usuario (30 de noviembre de 2026)

1. Incluir ciclismo de ruta, MTB, running, fuerza y estiramientos.
2. Mantener el coach conversacional con IA como posibilidad post-MVP; por decisión del usuario del 7 de diciembre de 2026, el coach interno y la conexión ChatGPT/MCP quedan aplazados mientras se refinan los flujos existentes.
3. Añadir revisión adaptativa automática semanal después del MVP, evitando complejidad innecesaria al inicio.
4. Desplegar una PWA para instalarla y usarla desde el celular.
5. Interfaz moderna y minimalista.

### Pendientes de configuración, no bloquean las fases iniciales

- Objetivos por deporte, disponibilidad semanal y sensores: recabarlos en onboarding, no asumirlos.
- Vía de despliegue privado, acceso fuera de casa y disponibilidad deseada: decidir en fase 5 según infraestructura existente y condiciones gratuitas verificadas.
- Modelo/proveedor de IA y presupuesto: decisión aplazada por el usuario (7 de diciembre de 2026); no implementar ni configurar conexiones mientras se refinan los flujos actuales.
- Horario de revisión automática: configurable cuando se implemente fase 6; mantener aprobación antes de aplicar/publicar cambios.

No inferir datos personales de otras cuentas.

## 17. Fuentes de partida y verificación

- Repositorio y README oficial del proyecto de terceros: https://github.com/Taxuspt/garmin_mcp (consultado 2026-11-30). Es la fuente prioritaria para capacidades, instalación, transporte, login y contratos; verificar el SHA seleccionado al implementar.
- README específico: https://github.com/Taxuspt/garmin_mcp/blob/main/README.md
- Biblioteca usada por el core: https://github.com/cyberjunky/python-garminconnect (revisar versión realmente instalada antes de usar una extensión).
- Issue upstream sobre timeouts en escrituras: https://github.com/Taxuspt/garmin_mcp/issues/248 (antecedente reportado, no evidencia de que siga ocurriendo en la versión fijada; diseñar reconciliación y probar).
- Documentación del protocolo MCP: https://modelcontextprotocol.io/
- SDK Python MCP: https://github.com/modelcontextprotocol/python-sdk

Las demás decisiones de arquitectura, flujos, modelos, endpoints y diseño de producto son propuestas de esta especificación, no capacidades garantizadas de Garmin.

## 18. Prompt de arranque para Codex

> Lee GARMIN_COACH_PLAN.md completo y las instrucciones AGENTS.md del repositorio. Implementa primero la fase 0, reutilizando Taxuspt/garmin_mcp como servicio externo fijado a un commit comprobado; no modifiques ni copies su core. Audita el repositorio actual y sus dependencias antes de decidir si crear o adaptar estructura. Comprueba herramientas y esquemas reales, prepara la arquitectura mínima ejecutable con modo demo, cliente MCP, autenticación documentada y pruebas de contrato. No utilices datos personales en fixtures ni escribas nada real en Garmin sin mi aprobación. Al terminar, entrega cambios concretos, comandos para levantar el proyecto, pruebas ejecutadas, matriz de capacidades y pendientes. Luego continúa con las fases 1, 2, 3, 4 y 5 para lanzar el MVP multideportivo como PWA moderna y minimalista. Deja la fase 6 (coach conversacional y revisión adaptativa automática) para después de validar el MVP. Verifica los criterios de aceptación. Si una decisión bloquea una fase, formula la pregunta concreta; si no, usa los supuestos configurables de este documento y avanza.
