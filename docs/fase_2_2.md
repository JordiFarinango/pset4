# PSet #4 · Fase 2.2

El 25 de noviembre de 2026 se construyeron las imágenes Linux y se desplegaron PostgreSQL, Kestra, Bridge y Spark. Los cuatro servicios terminaron `healthy`. Kestra inició por calendario una validación de la cohorte 2019 y la terminó en `SUCCESS`. La escritura en Snowflake permaneció deshabilitada.

## Preflight y liberación de recursos

| Medición | Antes de detener Kestra histórico | Después |
|---|---:|---:|
| RAM disponible en Windows | 5,123 GiB | 5,515 GiB |
| RAM disponible en Linux de Docker Desktop | 5,51 GiB | 8,67 GiB |
| Capacidad de Docker | 12 CPU y 9,647 GiB asignados | 12 CPU y 9,647 GiB asignados |
| Espacio libre en el directorio del proyecto | 1.011,16 GiB | 1.011,07 GiB |

El disco de Docker Desktop tenía aproximadamente 926 GiB libres después de la detención. El puerto TCP 8085 admitió el enlace exclusivo en loopback durante el preflight. Los puertos históricos 5432 y 8080 tenían escucha en la primera medición. Los umbrales de `infra/preflight.sh` se comprobaron con mediciones nativas equivalentes en Windows y en el Linux de Docker Desktop.

El primer inventario ya mostró cuatro contenedores académicos detenidos. Para el Kestra restante se observaron cero tareas activas, cero trabajos en ambas colas y ninguna coincidencia con lanzadores académicos en Windows. PostgreSQL histórico figuraba detenido y las consultas de ejecuciones desde la UI/API no respondían. La comprobación de actividad utilizó el endpoint en vivo del worker y las colas, que se volvieron a leer antes de ejecutar `docker stop -t 120 pset2-cayambe-kestra-1`. Kestra terminó con código 137 y Docker registró `OOMKilled=false`.

| Contenedor histórico | Estado inicial observado | Estado final | Salida |
|---|---|---|---:|
| `pset2-cayambe-kestra-1` | Activo e inactivo en tareas | `exited` | 137 |
| `pset2-cayambe-spark-1` | `exited` | `exited` | 143 |
| `pset2-cayambe-postgres-1` | `exited` | `exited` | 0 |
| `pset3-ml-mlflow-1` | `exited` | `exited` | 137 |
| `pset3-experimentos-mlflow-1` | `exited` | `exited` | 137 |

Se verificaron antes y después los seis volúmenes históricos identificados. Los contenedores detenidos y los volúmenes siguen presentes. La única detención ejecutada en esta fase fue la del Kestra histórico. [Evidencia de preflight](evidencia/fase_2_2/preflight.json).

## Servicios y pruebas en Linux

| Servicio | Verificación real | Máximo de `docker stats` observado | `memory.peak` del contenedor final |
|---|---|---:|---:|
| PostgreSQL | 18.6. `pg_isready` confirmó disponibilidad. | 82,99 MiB | 184,32 MiB |
| Kestra | 2.0.9 OSS y Java 25.0.5. `/ping` devolvió HTTP 200 en el puerto 8085. | 1.167,36 MiB | 1.263,28 MiB |
| Bridge | Python 3.12.12, dbt-core 1.11.11, dbt-snowflake 1.11.3, PyArrow 26.0.1 y `pip check` correcto. Leyó el contrato de 15, 6 y 20 campos. | 167,50 MiB | 226,66 MiB |
| Spark | 3.5.8, Scala 2.12.18, Java 17.0.17 y Python 3.10.12. Completó el job pequeño. | 480,10 MiB | 426,73 MiB |

El máximo conjunto en una muestra de `docker stats` fue **1.774,39 MiB**. El mínimo de RAM disponible observada en Windows durante el build, el arranque y los ensayos fue **2.236,9 MiB**. Las muestras recuperan también intentos anteriores al contenedor Spark final. `memory.peak` es el máximo acumulado del cgroup de cada contenedor final y se informa por separado. [Muestras resumidas](evidencia/fase_2_2/memoria-resumen.json), [versiones](evidencia/fase_2_2/servicios-y-versiones.txt) y [estado final](evidencia/fase_2_2/servicios-finales.txt).

Kestra recibió HTTP 200 desde los dos ejecutores en redes internas separadas. Se comprobó que el directorio de Snowflake montado en Bridge estaba vacío y que Spark carecía de ese montaje. Las credenciales nuevas se cargaron en PostgreSQL y Kestra y quedaron fuera del repositorio con ACL restringida.

La primera ejecución de Spark encontró que Snappy intentaba cargar una biblioteca nativa desde `/tmp` con `noexec`. Después se observaron errores de creación de hilos y procesos bajo el límite de 128. El intercambio quedó sin compresión y el lanzador usa `local[1]`, GC serial y una partición de shuffle. Se agruparon los controles de conteo, grano y saldo en un agregado. Se mantuvieron los límites, la raíz de solo lectura y `noexec`.

El job pequeño usó **dos obligaciones y dos movimientos creados para la prueba**. Escribió 2 filas y 20 columnas que Bridge releyó desde el volumen de salida. Se conservaron `decimal128(16, 2)`, `timestamp[us, tz=UTC]`, área y canal nulos y una etiqueta inmadura nula. El pago neto del día 90 fue de 4.575 centavos, con saldo cero. El reverso del día 91 solo aumentó el conteo. La OBT histórica quedó fuera de las imágenes. Pasaron las nueve pruebas locales. La comprobación de dbt en esta fase fue de versiones y dependencias. [Resultado Parquet](evidencia/fase_2_2/spark-parquet.json) y [log del job confirmado](evidencia/fase_2_2/spark-smoke-confirmado.log).

## Ejecuciones de Kestra

Namespace `pset4.sintetico`, flujo `ingesta`. Horas del 25 de noviembre de 2026 en `America/Guayaquil`.

| Origen | Execution ID | Revisión | Hora programada | Inicio efectivo | Fin | Estado |
|---|---|---:|---|---|---|---|
| Manual | `YnWwHgBFPIibtzpDiPJOT` | 1 | — | 21:44:12.594 | 21:44:29.482 | `SUCCESS` |
| `demostracion_acotada`, Schedule | `1RQ0GOrx3QQNzJJ6uymf2F` | 2 | 21:48:00.000 | 21:48:06.642 | 21:48:09.927 | `SUCCESS` |

La validación manual recorrió secuencialmente las seis cohortes y sus recibos sumaron **12.000 obligaciones y 18.988 movimientos**. La validación programada ejecutó la cohorte 2019 y devolvió **2.000 obligaciones y 3.229 movimientos**. Su recibo coincidió con la iteración 2019 de la ejecución manual en identidad de partición, conteos y huellas. La secuencia de la iteración programada `Qe0iwEHVotlPJ9SwIcjl1` fue `raw=SUCCESS`, `dbt_gold=SKIPPED`, `spark=SKIPPED`, `publicar=SKIPPED`. El job Spark pequeño fue una prueba independiente.

| Campo del recibo programado | Valor observado |
|---|---|
| Partición 2019 | `5313f67fac9e1345e34fbf419b3a33aa66a944673ec460e347720cc9d9bedf3f` |
| Huella tipada de obligaciones | `4929fc28c4b0012f5ef995c4b3eac8d7251ef65262668044200236da0ff46be8` |
| Huella tipada de movimientos | `55ef9fabd03392e65007e257a95847b309d88153ccd241b5ae163430d37ffa4e` |

La API atribuyó automáticamente la ejecución al trigger de tipo `Schedule`. El minuto de prueba se registró en el programador antes del disparo. Se restauró el YAML habitual como revisión **3** y se confirmó que `demostracion_acotada` quedó deshabilitado y `revision_mensual` activo en modo validación. [Ejecución programada](evidencia/fase_2_2/programada.json), [recibos programados y secuencia](evidencia/fase_2_2/programada-recibos.json), [recibos manuales](evidencia/fase_2_2/manual-recibos.json), [calendario armado](evidencia/fase_2_2/calendario-programador.json) y [calendario restaurado](evidencia/fase_2_2/calendario-restaurado.json).

## Pantallas para capturar

1. En Docker Desktop abre **Containers**, expande **pset4-synthetic** y encuadra los cuatro contenedores con estado saludable y el puerto publicado de Kestra. El equivalente en terminal es el listado guardado en el estado final.
2. En [Flows local](http://127.0.0.1:8085/ui/main/flows), abre **pset4.sintetico → ingesta**. Captura **Overview** para el flujo importado y **Revisions** comparando las revisiones **2 y 3** para mostrar el minuto de demostración y la restauración. En **Triggers**, captura `revision_mensual` activo y `demostracion_acotada` deshabilitado. [Navegación de flujos de Kestra](https://kestra.io/docs/ui/flows).
3. Abre la [ejecución programada](http://127.0.0.1:8085/ui/main/executions/pset4.sintetico/ingesta/1RQ0GOrx3QQNzJJ6uymf2F). En **Overview**, encuadra el Execution ID, `SUCCESS`, la revisión 2 y el trigger `demostracion_acotada`. Para mostrar el contraste, abre la [ejecución manual](http://127.0.0.1:8085/ui/main/executions/pset4.sintetico/ingesta/YnWwHgBFPIibtzpDiPJOT). [Navegación de ejecuciones de Kestra](https://kestra.io/docs/ui/executions).
4. En la misma ejecución programada, abre **Gantt → periodos → Iterations** y selecciona la iteración `Qe0iwEHVotlPJ9SwIcjl1`. Captura el Gantt de esa iteración y, en **Input/Output**, la salida de la tarea `raw` con HTTP 200, `FUENTE_VERIFICADA`, conteos y huellas. [Vista de iteraciones de Kestra](https://kestra.io/docs/tutorial/flowable).

La cuenta de acceso al Kestra nuevo es `pset4@local.invalid`. La contraseña se consulta localmente en el archivo `kestra.env` debajo de `%LOCALAPPDATA%\pset4-synthetic-secrets`. Captura la evidencia una vez autenticado, con el archivo de credenciales cerrado.

## Cambios y alcance pendiente

- Correcciones de ejecución en `ingesta/worker.py`, `spark/build_obt_pset4.py` y `spark/worker.py`. Fixture reproducible en `tests/smoke_linux.py`.
- Actualizaciones en README y documentación de arquitectura, operación, contratos y cambios. El hold-out 2024 se conserva para evaluación histórica. La simulación priorizará cohortes sintéticas posteriores, independientes y con maduración explícita.
- Quedaron mejor sustentadas las observaciones sobre Kestra, calidad de fuente, Spark, infraestructura y frecuencia efectiva. Las observaciones sobre Snowflake, persistencia de capas y reconstrucción integral requieren sus pruebas de integración.

La Fase 2.2 demuestra que el calendario inicia la validación local. El siguiente paso, sujeto a autorización, es preparar el destino sintético y ejecutar una primera cohorte con `dbt build`, publicación y relectura. El disparo programado con escritura, la recuperación de fallos y la paridad de las 12.000 filas quedan para fases posteriores.
