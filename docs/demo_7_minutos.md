# Demostración de máximo siete minutos

Preparar el host y verificar memoria, permisos, URL y alias en una toma previa. Abrir únicamente vistas con datos sintéticos. El recorrido usa ejecuciones auténticas ya guardadas cuando una espera excede la duración del video.

| Tiempo | Qué mostrar | Qué decir |
|---|---|---|
| 0:00–0:45 | Ejecutar `python -m infra.arrancar` y mostrar el Compose único, contenedores y salud. | Es un solo arranque y conserva contenedores y volúmenes existentes. |
| 0:45–1:45 | Kestra, corrida histórica de carga, `dbt build` con 17 nodos y recibo Spark de 2.000 × 20. Abrir el contraste aislado. | La carga histórica llegó a OBT. El ensayo nuevo escribió vistas solo en la base aislada y regeneró la OBT de 2019. |
| 1:45–2:35 | API. Enviar un caso de `tests/fixtures/fase_4_1/muestra.json` con UUID de demostración autorizado o recuperar el recibo 200. Enviar un caso con zona `Z4` para ver 422. | El score individual sugiere revisión. El cupo es una política semanal distinta. |
| 2:35–3:15 | Abrir el recibo MLflow de `v1 → v2 → v1` y los identificadores de imagen antes y después. | El rollback técnico fue una prueba. El alias vigente conserva v1. |
| 3:15–4:15 | Streamlit, lote 08, alerta de área, AUC y costo del lote. Mostrar una alerta estacional conservada. | La deriva inducida se detectó. Las señales estacionales se documentaron y los umbrales quedaron congelados. |
| 4:15–5:30 | Kestra del calendario, pausa guardada, comparación del hold-out y recuperación del rechazo. | El ajuste por calendario produjo v3. El costo aumentó 0,020 por obligación. La decisión humana rechazó la promoción. |
| 5:30–6:05 | Mostrar recibos de respaldo automático y manual. En una ventana controlada, usar el interruptor vacío en el directorio de control y retirarlo en la misma toma. | El respaldo devuelve el score de la regla. La operación municipal sigue deshabilitada. |
| 6:05–6:50 | Gráfico de costos, meta propuesta y matriz final. | La simulación redujo 2,71 % frente a la regla, por debajo de la meta del 10 %. |
| 6:50–7:00 | Identificar documentación y cerrar. | Añadir el enlace de grabación al documento técnico después de aprobarlo. |

Evitar reejecutar tuning y reentrenamientos para grabar. Mantener en pantalla la diferencia entre registro de v3, prueba de rollback y promoción rechazada. Verificar al terminar que `champion=1`, `challenger=3` y que el interruptor manual no quedó activo.

## Capturas para anexar

- Docker. Mostrar los diez servicios saludables con los nombres y puertos de la instalación y el recibo de preservación.
- Kestra. Capturar el grafo de la carga original `3CNwWBBbl7qeKB0TrEVklg` y la vista de los recibos `4okcc9FmdlcNsfjeTzFPbP` y `1w3YHS48r0sX0tfPOzf6oP`. Capturar el `PAUSED` ya guardado y la recuperación `6CHVqnepPCn0Coy5zzNDWm` en `SUCCESS`.
- Snowflake. Mostrar Query History con el rol académico y los Query IDs del dbt aislado. Abrir conteos de Gold, una predicción con su UUID y run, monitoreo del lote 08 y la fila `RECHAZADO` de reentrenamiento. Ocultar identificadores de acceso y configuración sensible.
- MLflow y API. Mostrar aliases vigentes, carga v1, los HTTP 200 y 422 y el recibo del rollback técnico. Usar el registro de respaldo del mismo ensayo.
- Streamlit. Mostrar la alerta de log-área del lote 08, los costos por estrategia y el hito del calendario con la decisión humana.
- Después de la publicación autorizada. Capturar CI en verde, publicación en GHCR y etiqueta que coincida con el SHA probado. Añadir el enlace de la grabación al memo en la última revisión.
