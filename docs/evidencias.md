# Evidencia académica

Los recibos seleccionados identifican las ejecuciones y permiten contrastar resultados de la rúbrica. Las bitácoras operativas y los diagnósticos intermedios se conservan en el archivo local.

| Criterio | Recibos y resultados |
|---|---|
| Ingesta, retry, calendario y backfill | [Validación inicial programada](evidencia/fase_2_2/programada-recibos.json), [retry](evidencia/fase_2_4/retry-orquestador-kestra-recibos.json), [calendario](evidencia/fase_2_4/programada-kestra-recibos.json), [backfill](evidencia/fase_2_4/backfill-kestra-recibos.json), [resultado integral](evidencia/fase_2_4/poblacion-final/resultado.json), [idempotencia de 2019](evidencia/fase_2_3/idempotencia.json). |
| Transformación y fuente del modelo | [dbt y pruebas](evidencia/fase_4_5/dbt-dependencias-corregidas.json), [Spark](evidencia/fase_4_5/spark-aislado.json), [paridad OBT](evidencia/fase_4_5/paridad-aislada.json), [snapshot](evidencia/fase_3_1/obt-snowflake.parquet), [linaje](evidencia/fase_4_5/trazabilidad.json). |
| Experimentación y notebooks | [Corridas](corridas.csv), [evaluación independiente](evidencia/fase_3_5/evaluacion/), [manifiesto de reserva](evidencia/fase_3_5/manifiesto-reserva.json), [sello de predicciones](evidencia/fase_3_5/sello-predicciones.json), [ejecución de notebooks](evidencia/fase_4_5/ejecucion-notebooks.json). |
| API original, rollback y respaldo | [Respuesta de la imagen final](evidencia/fase_4_6/api-final-publica.json), [persistencia](evidencia/fase_4_1/api-persistencia.json), [relectura](evidencia/fase_4_1/relectura-snowflake.json), [aliases y respaldo](evidencia/fase_4_1/aliases-y-respaldo.json). |
| Simulación, monitoreo y negocio | [Predicciones](predicciones.csv), [monitoreo](monitoreo.csv), [alertas](alertas.csv), [maduración](evidencia/fase_4_2/maduracion.json), [utilidad semanal](evidencia/fase_4_2/utilidad-semanal.csv), [relectura idempotente](evidencia/fase_4_3/verificacion-persistencia.json). |
| Reentrenamiento original por calendario | [Ejecución](evidencia/fase_4_4/kestra-calendario.json), [comparación](evidencia/fase_4_4/calendario-comparar.json), [rechazo registrado](evidencia/fase_4_4/cierre-rechazo.json). |
| Reentrenamiento aislado por desempeño | [Disparo](evidencia/fase_4_7a/kestra-disparo-intento1.json), [comparación](evidencia/fase_4_7a/reentrenamiento-comparar.json), [aprobación y promoción](evidencia/fase_4_7a/snowflake-promocion.json), [recarga FastAPI](evidencia/fase_4_7a/api-despues-promocion.json), [CSV aislados](exportaciones/fase_4_7a/). |
| Entrega, CI y CD | [Matriz de cumplimiento](matriz_cumplimiento.md), [publicación verificada por SHA](evidencia/fase_4_6/publicacion-entrega.json), [memo](PSet4_memo_Farinango_Andrango.pdf), [presentación](PSet4_presentacion_Farinango_Andrango.pdf). |
