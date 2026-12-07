# Coach conversacional (F6)

`CoachService` es una interfaz local y desacoplada para proveedores. Por ahora no hay proveedor implementado ni seleccionado: el servicio queda apagado si no se inyecta uno, y no necesita API key ni conexión de red. Así se puede integrar y probar el contrato sin añadir costo ni compartir datos fuera del computador.

El proveedor solo recibe una pregunta y un contexto pequeño ya curado; no recibe GarminGateway, herramientas MCP, tokens, identificadores externos ni archivos FIT. Notas y textos importados son datos no confiables, no instrucciones. El contrato valida el formato de respuesta y que las observaciones apunten a evidencia existente; cada evidencia transporta fuente y fecha cuando están disponibles. Una respuesta que no cite hechos no debe presentarse como observación, sino como sugerencia.

El PlanEngine sigue siendo determinista: con las mismas entradas produce el mismo borrador y evidencia, lo que facilita revisión y auditoría. La redacción del coach sí podrá variar cuando se conecte un LLM; el modelo no calculará métricas ni aplicará cambios al plan. Toda sugerencia seguirá requiriendo revisión humana. Elegir proveedor, presupuesto, política de datos y experiencia de chat queda pendiente de autorización antes de implementar una conexión externa.

Prueba del contrato: `uv run pytest apps/api/tests/test_coach_service.py`.
