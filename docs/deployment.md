# Prioridad local y despliegue posterior

**Decisión vigente:** continuar exclusivamente con uso local en el computador del usuario. No se trabajará por ahora en acceso remoto, publicación ni instalación móvil vía Internet. La aplicación usa Next.js como interfaz, FastAPI como API local y `Taxuspt/garmin_mcp` como proceso hijo MCP por `stdio`. No se usan contenedores. SQLite conserva una caché de actividades.

```text
Navegador local → Next.js (localhost:3000) → FastAPI (127.0.0.1:8000)
                                                └─ SDK MCP → garmin_mcp (stdio) → Garmin Connect
SQLite local: data/garmin_demo.db o data/garmin_real.db
Tokens privados: AppData/Local/GarminCoach/tokens
```

El backup/restauración SQLite documentado y validado está en [sqlite-backup-restore.md](sqlite-backup-restore.md). Las copias se crean fuera del repositorio, los tokens quedan excluidos y la restauración siempre usa una ruta nueva.

La interfaz prioriza botones y vistas: estado de conexión, sincronización y actividades. Por decisión del usuario (2026-12-07), tanto el coach interno como la conexión de ChatGPT mediante MCP se dejan para después; por ahora puede consultar sobre sus entrenamientos directamente en ChatGPT, sin enlace automático a la base local. El login Garmin usa `garmin-mcp-auth` del SHA upstream fijado; credenciales y MFA se introducen en una terminal local, nunca en la web ni en el chat. Tras autenticar, se reinicia la API para que MCP cargue los tokens.

La API sirve la caché SQLite al arrancar sin esperar la inicialización de Garmin MCP. La conexión MCP continúa en segundo plano; un job interrumpido se reanuda después de ese intento. La página distingue el estado «conectando» de «no disponible».

El alcance actual de la PWA es la experiencia local responsive y su shell/fallback offline; el acceso desde el celular queda aplazado. Si se retoma el acceso remoto, habrá que elegir una vía privada, implementar autenticación de usuario y HTTPS, y verificar persistencia y respaldo de datos y tokens. Vercel y otros hosts son opciones futuras por evaluar. No hay servicios externos contratados ni desplegados.

Los pasos de diagnóstico local, recuperación segura y actualización/rollback de Garmin MCP están en el [runbook operativo](operations-runbook.md). El runbook no habilita acceso remoto ni cambia la versión fijada.
