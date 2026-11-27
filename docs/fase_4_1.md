# Fase 4.1 · API, persistencia y entrega

## Servicio y política

| Ruta | Resultado |
|---|---|
| `GET /salud` | Disponibilidad del proceso y estado de configuración de persistencia. |
| `GET /modelo` | Versión, alias, umbral, run ID, SHA, tipo de score y motivo de respaldo cuando aplica. |
| `POST /predecir` | Valida las ocho features aprobadas. Devuelve ID, probabilidad, score, recomendación, metadatos, timestamp UTC, linaje y latencia. |

Enviar `Idempotency-Key` como UUID generado por el cliente. Un UUID repetido con la misma entrada devuelve la respuesta almacenada cuando la persistencia está habilitada. Un UUID que se reuse con otra entrada recibe HTTP 409. Un campo fuera del contrato o una clave inválida recibe HTTP 422. Ante persistencia incierta, HTTP 503 permite repetir con el mismo UUID. El detalle de Snowflake queda en logs internos sanitizados.

El umbral individual de 0,54 proviene de desarrollo y solo sugiere revisión. La regla académica usa su score y un umbral de 0,50. Su respuesta incluye `probabilidad: null` porque el score heurístico tiene una interpretación distinta. El batch diario propuesto acumulará emisiones recientes y permitirá reintentar fallos sin perder una semana. La revisión humana semanal UTC aplicará el cupo del 10 % sobre el conjunto de la semana. La función de ranking limita a `floor(N × 0,10)`, ordena por score descendente y desempata por SHA-256 de la clave. Las acciones municipales reales permanecen deshabilitadas. La programación y la simulación corresponden a otra fase. [Contrato para los hitos siguientes](../config/operacion_fase_4_1.json).

## Persistencia académica

El destino exclusivo es `PSET4_SINTETICO.PREDICCION_ACADEMICA.PREDICCIONES`. El usuario de servicio reutiliza la identidad autenticada y la verificación de cuenta, rol, warehouse y clasificación. La API guarda la entrada validada, la respuesta original, la versión, el run ID, SHA, latencia, respaldo y linaje hasta la OBT, sus ejecuciones y las tablas Gold. La trazabilidad es de la fuente de entrenamiento. Las ocho features de la petición no incluyen una clave de obligación histórica.

La cuenta trial rechazó tablas híbridas. La versión aceptada usa tablas estándar. Cada escritor inicia una transacción, actualiza una única fila de `CONTROL_ESCRITURA` y relee el UUID antes de insertar. El bloqueo de la actualización se mantiene hasta COMMIT o ROLLBACK. La PK declarada en la tabla estándar documenta el grano. La unicidad operativa proviene del escritor serializado y de la verificación de hasta dos filas por UUID. Los escritores directos deben respetar el mismo protocolo. El rol de servicio posee SELECT e INSERT en predicciones y SELECT y UPDATE en la tabla de control. [SQL aplicado](../snowflake/fase_4_1_aprovisionar.sql) · [Bloqueos de Snowflake](https://docs.snowflake.com/en/sql-reference/transactions#resource-locking).

## Docker y respaldo

El despliegue conserva `pset4-synthetic` (PostgreSQL, Kestra, Bridge y Spark) y `pset4-tracking` (MLflow y API) como proyectos Compose coordinados. Así se conservan nombres, servicios, puertos y volúmenes. El API se publica solo en loopback, por defecto en 8000. El overlay de persistencia añade el montaje de secretos de servicio en modo lectura. Los otros servicios pueden iniciarse secuencialmente con `python -m infra.stack41 --snowflake` y las variables de operación ya usadas por el proyecto. Definir `PSET4_SNOWFLAKE_DIR` con el directorio autorizado y escoger `PSET4_API_PORT` solo si el predeterminado está ocupado. [Overlay API](../docker-compose.api.yml) · [Overlay Snowflake](../docker-compose.api-snowflake.yml).

Para el respaldo manual, crear el archivo vacío `.runtime/fase_4_1/control/respaldo`. Quitar el archivo restaura la selección por alias. El servicio comprueba el alias con MLflow y guarda en memoria el paquete ya verificado para la versión activa. Una resolución fallida o un artefacto fuera del contrato activa la regla aprobada. Los tres criterios observables de retirada son una discrepancia confirmada de contrato o linaje, tres sondas consecutivas con fallback automático y costo semanal maduro superior a la regla durante dos semanas consecutivas al 10 %. [Criterios y gates futuros](../config/operacion_fase_4_1.json).

## Pruebas y publicación

`python -m pytest -q tests/test_fase_4_1.py` cubre contrato, reproducción de métricas, los dos comportamientos de negocio, respaldo, rollback, persistencia, reintentos y concurrencia. El champion original se exportó nuevamente con `mlflow.sklearn.save_model` sin ajuste. La muestra y el Parquet offline contienen features y etiquetas sintéticas y quedan versionados sin identificadores de obligación. [Muestra](../tests/fixtures/fase_4_1/muestra.json) · [Recibo de la exportación](../tests/fixtures/fase_4_1/metricas.json) · [Evidencia pytest](evidencia/fase_4_1/pytest-linux.xml).

El workflow CI ejecuta pytest y Docker build en push y PR. El CD se dispara tras CI exitoso sobre un push propio de `main`, recupera el SHA que pasó los controles y publica la imagen en GHCR con ese SHA. La ejecución remota y la publicación quedan pendientes de una publicación autorizada. [CI](../.github/workflows/ci.yml) · [CD](../.github/workflows/cd.yml) · [GitHub Packages](https://docs.github.com/en/packages/managing-github-packages-using-github-actions-workflows/publishing-and-installing-a-package-with-github-actions).

## Resultados verificados

| Comprobación | Resultado |
|---|---|
| API en Docker | Las tres rutas respondieron en `127.0.0.1:8001`. `POST /predecir` devolvió 200 con probabilidad 0,637009 y decisión `revisar`. La entrada inválida devolvió 422 y la colisión de UUID con otra entrada devolvió 409. |
| Snowflake | Tres solicitudes concurrentes y un reintento devolvieron la misma respuesta y el mismo UUID. La relectura desde otra sesión con `PSET4_ETL_USER` y `PSET4_ETL_ROLE` encontró una fila y cotejó entrada, resultado, versión, latencia y linaje. La predicción por respaldo manual también persistió y se releyó con su propio UUID. |
| Registry | Champion pasó de logística v1 a SVC v2 y volvió a v1. Coincidieron ID de contenedor, imagen y hora de arranque antes y después. Se verificaron los aliases finales `champion=1` y `challenger=2`. |
| Respaldo | La ausencia temporal del alias activó automáticamente la regla académica. El interruptor por archivo activó el respaldo manual y permitió producir una predicción sin probabilidad. Al quitarlo se recuperó v1. |
| Pytest y modelo offline | 14 tests pasaron sobre la imagen Linux final. Se reprodujeron 4.000 scores del champion y ocho métricas de la Fase 3.5. La prueba de reintento simula pérdida de confirmación después del COMMIT. |
| Servicios | API, MLflow, Kestra, PostgreSQL, Bridge y Spark estaban saludables al cierre. La API usó 8001 porque un proceso ajeno ocupaba 8000. El valor predeterminado de Compose sigue siendo 8000. |

Para el UUID `96f94f3f-7e3b-4bf1-acb9-8db9e6b2c02b`, el Query ID del INSERT fue `01c8af8a-030a-1fd2-0013-16ae000bd352` y el de relectura independiente fue `01c8af8a-030a-1fd2-0013-16ae000bd37a`. Para el respaldo, los Query ID fueron `01c8af89-030a-1edd-0013-16ae000bc54a` y `01c8af8a-030a-2135-0013-16ae000c2086`. [API y concurrencia](evidencia/fase_4_1/api-persistencia.json) · [Query IDs](evidencia/fase_4_1/api-query-ids.log) · [Relectura principal](evidencia/fase_4_1/relectura-snowflake.json) · [Relectura del respaldo](evidencia/fase_4_1/relectura-respaldo.json).

[Rollback y respaldo](evidencia/fase_4_1/aliases-y-respaldo.json) · [Contenedor antes](evidencia/fase_4_1/docker-antes-rollback.json) · [Contenedor después](evidencia/fase_4_1/docker-despues-rollback.json) · [Aliases finales](evidencia/fase_4_1/aliases-finales.json) · [Pytest Linux](evidencia/fase_4_1/pytest-linux.xml) · [Salud al cierre](evidencia/fase_4_1/servicios-cierre.log).

## Incidencias

- El preflight inicial bloqueó el build con menos de 5 GiB disponibles. El build se inició después de recuperar margen y los servicios siguieron activos. [Primer preflight](evidencia/fase_4_1/build/preflight-primer-intento.json) · [Preflight final](evidencia/fase_4_1/preflight-cierre.json).
- El cliente recibió HTTP 403 con el nombre interno de MLflow y un error de URI en la descarga por alias. La API usa la IP privada resuelta por Docker y configura explícitamente ambas URI de MLflow. El servidor conserva su filtro de hosts. [Diagnóstico](evidencia/fase_4_1/mlflow-host-inicial.json).
- Al cargar SVC v2, la copia de código del artefacto intentó importar utilidades de pruebas ausentes en Docker. La descarga sigue resolviéndose por alias. La API comprueba la huella del binario y lo carga mediante las clases locales aprobadas. En la reexportación offline fue necesario declarar `numpy.dtype` como tipo permitido de `skops`. [Error de importación](evidencia/fase_4_1/svc-importacion-inicial.log) · [Build de la corrección](evidencia/fase_4_1/build-correccion-svc/proceso.log).
- Pytest registró una advertencia de deprecación de Starlette para el cliente HTTP de pruebas. [Salida completa](evidencia/fase_4_1/pytest-linux.log).

## Capturas y pendientes

| N.º | Captura |
|---:|---|
| 41 | API en `127.0.0.1:8001` con `/salud`, `/modelo` y una respuesta válida de `/predecir`. |
| 42 | Evidencia HTTP de las tres solicitudes concurrentes, del reintento y de los estados 409 y 422. |
| 43 | Snowsight Query History para los dos INSERT y sus relecturas. Mostrar solo el esquema académico, el Query ID y el resultado. |
| 44 | MLflow con aliases finales y recibo del ciclo v1 → v2 → v1. Mostrar los IDs de imagen y contenedor antes y después. |
| 45 | Respuestas de respaldo automático y manual y fila releída con la marca de respaldo. |
| 46 | Docker con los seis servicios saludables y resumen de los 14 tests Linux. |
| 47 | GitHub Actions y GHCR después de la primera ejecución remota autorizada. |

Quedan las capturas y la comprobación remota de GitHub Actions y GHCR. Se comprobó localmente la etiqueta GHCR por SHA sobre la imagen probada. Los workflows están versionados. La simulación, el monitoreo programado y el reentrenamiento se mantienen como contratos para los siguientes hitos.
