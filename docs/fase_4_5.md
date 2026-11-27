# Fase 4.5 · Integración y auditoría final

Se cotejó el repositorio con las secciones 1–11 y la rúbrica de `CD-PSet-4.pdf`. La raíz de la entrega es `pset_4`. El alcance verificado, sus límites y la evidencia de cada criterio están en la [matriz de cumplimiento](matriz_cumplimiento.md).

## Resultados

| Control | Resultado | Evidencia |
|---|---|---|
| Arranque | `python -m infra.arrancar` aplicó el Compose canónico a los cinco proyectos existentes. Los diez contenedores conservaron identificadores y montajes de volúmenes, y terminaron saludables. El perfil unificado pasó `config --quiet`. | [Recibo de preservación](evidencia/fase_4_5/compose-preservacion.json) · [Arranque desde cero](../README.md#arranque) |
| Kestra aislado | `4okcc9FmdlcNsfjeTzFPbP` recuperó las seis publicaciones sin reescribirlas. `1w3YHS48r0sX0tfPOzf6oP` reconoció la verificación de 2019. Ambas terminaron en `SUCCESS`. Se detuvieron los cuatro servicios de ensayo y se conservaron sus volúmenes. | [Reconciliación](evidencia/fase_4_5/ingesta-reconciliar-recibos.json) · [Repetición](evidencia/fase_4_5/ingesta-repetir-recibos.json) |
| dbt y Spark | `dbt build` completó 8 vistas y 9 pruebas. Las ocho vistas se escribieron exclusivamente en `PSET4_VALIDACION_AISLADA`. Gold reconcilió 12.000 obligaciones y 18.988 movimientos. La prueba se repitió con dbt 1.11.17 y el adaptador Snowflake 1.12.5, con 17 resultados aprobados en el mismo destino aislado. Spark reprodujo la OBT 2019 de 2.000 filas y 20 columnas con la misma huella histórica. El ledger de seis cohortes y los objetos originales coincidieron antes y después. | [dbt actualizado y Query IDs](evidencia/fase_4_5/dbt-dependencias-corregidas.json) · [Spark](evidencia/fase_4_5/spark-aislado.json) · [Paridad](evidencia/fase_4_5/paridad-aislada.json) |
| Trazabilidad | Se releyó la predicción académica en Snowflake con el rol de servicio. Coincidieron el UUID, la huella, el run, el Git SHA, el snapshot OBT, Gold y las seis ejecuciones. Se enlazaron el score y la madurez del lote 08 con monitoreo y la comparación del calendario con el rechazo en Snowflake. MLflow conserva `champion=1` y `challenger=3`. | [Trazabilidad](evidencia/fase_4_5/trazabilidad.json) |
| API | La validación de la imagen final confirmó la carga de champion, HTTP 200 y 422. Las pruebas de respaldo verificaron la recuperación de v1. La persistencia y la concurrencia se respaldan con los recibos auténticos de la Fase 4.1 y la relectura de esta fase. | [API final](evidencia/fase_4_6/api-final-publica.json) · [Concurrencia y rollback](fase_4_1.md) |
| Notebooks y pruebas | Los siete notebooks se ejecutaron secuencialmente desde kernels nuevos, con cero errores y salidas guardadas. Los dos de producción inicial filtran las ocho semanas de 2027 aunque los CSV también incluyan 2028–2029. Pasaron 49 pruebas y 9 subpruebas, aceptación del contrato y diagnóstico de calidad. Pytest mostró un aviso de deprecación de TestClient. Una copia de los candidatos a Git reprodujo las 49 pruebas y los siete notebooks tras incluir los gráficos congelados requeridos. | [Notebooks](evidencia/fase_4_5/ejecucion-notebooks.json) · [Pytest XML](evidencia/fase_4_5/pytest.xml) |
| CSV | La revisión de 4.5 verificó las huellas y claves del inventario original: 2.384 predicciones, 12 monitoreos, 34 alertas, 412 corridas y un rechazo. Los CSV consolidados del cierre añaden la corrida y la promoción aisladas. Las 21 alertas originales están dentro del acumulado de 34. Se cotejaron las corridas completas y el filtro `fase=reentrenamiento` mediante `mlflow.search_runs`. | [Huellas y conteos](evidencia/fase_4_5/csv-verificados.json) |

La Fase 2.5 queda cerrada para la reconciliación real de publicaciones y la ejecución de las pruebas corregidas de dbt. El proyecto aislado leyó el RAW sintético autorizado y generó la OBT en un volumen de intercambio. El ensayo regeneró localmente una OBT. El arranque integral desde volúmenes vacíos queda pendiente.

## Reproducibilidad y límites

El Compose canónico preservó los servicios y volúmenes de la instalación académica. dbt y Spark se verificaron por separado en un destino aislado de Snowflake. El arranque integral desde volúmenes vacíos queda pendiente por RAM.

Las imágenes finales de Bridge y FastAPI se comprobaron posteriormente. CI construyó ambas y CD publicó FastAPI con la revisión OCI del SHA verificado. [Publicación](evidencia/fase_4_6/publicacion-entrega.json).

La evaluación de TabPFN cubrió tres folds con una configuración. El tuning completo sigue pendiente. El costo de la simulación original bajó 2,71 % frente a la regla, por debajo del 10 % planteado. [Matriz de cumplimiento](matriz_cumplimiento.md).
