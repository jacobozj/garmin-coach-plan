# Prioridad local y despliegue posterior

**Decisión actual:** primero construir una aplicación que funcione en el computador del usuario: Next.js como interfaz, FastAPI como API local y `Taxuspt/garmin_mcp` como proceso hijo MCP por `stdio`. No se usan contenedores. SQLite conserva una caché de actividades; ampliar almacenamiento y elegir alojamiento remoto son decisiones posteriores.

```text
Navegador local → Next.js (localhost:3000) → FastAPI (127.0.0.1:8000)
                                                └─ SDK MCP → garmin_mcp (stdio) → Garmin Connect
SQLite local: data/garmin_demo.db o data/garmin_real.db
Tokens privados: AppData/Local/GarminCoach/tokens
```

El backup/restauración SQLite documentado y validado está en [sqlite-backup-restore.md](sqlite-backup-restore.md). Las copias se crean fuera del repositorio, los tokens quedan excluidos y la restauración siempre usa una ruta nueva.

La interfaz prioriza botones y vistas: estado de conexión, sincronización y actividades. El chat en lenguaje natural permanece posterior al MVP. El login Garmin usa `garmin-mcp-auth` del SHA upstream fijado; credenciales y MFA se introducen en una terminal local, nunca en la web ni en el chat. Tras autenticar, se reinicia la API para que MCP cargue los tokens.

La API sirve la caché SQLite al arrancar sin esperar la inicialización de Garmin MCP. La conexión MCP continúa en segundo plano; un job interrumpido se reanuda después de ese intento. La página distingue el estado «conectando» de «no disponible».

Para una futura PWA remota, reevaluar Vercel para Next.js y un host Python persistente para API + MCP sin exigir contenedores. Antes de publicar datos reales habrá que implementar autenticación de usuario, HTTPS, respaldo/restauración y almacenamiento persistente de datos y tokens. No hay servicios externos contratados ni desplegados.

Los pasos de diagnóstico local, recuperación segura y actualización/rollback de Garmin MCP están en el [runbook operativo](operations-runbook.md). El runbook no habilita acceso remoto ni cambia la versión fijada.
