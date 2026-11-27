# PSet #4 · Fase 2.4 · retry, ingesta programada y backfill

La OBT completa quedó publicada y verificada en `PSET4_SINTETICO.OBT.OBT_PREDIAL`. Las 12.000 filas de las cohortes 2019–2024 coincidieron con la referencia histórica en las 20 columnas, con cero duplicados y cero diferencias. La fase acreditó un retry de tarea, una carga disparada por calendario y cuatro recuperaciones secuenciales por ventana.

## Preflight y línea base

El 26 de noviembre de 2026 se comprobó el directorio `pset_4`, la conservación de cinco contenedores históricos detenidos y seis volúmenes históricos, y la salud de PostgreSQL, Kestra, Bridge y Spark. Docker Linux mostró 12 CPU, 9,647 GiB asignados y 7.857.668 KiB disponibles. Windows tenía 5,435 GiB de memoria disponible y 1.011,164 GiB libres en la unidad del proyecto. Kestra registró 80,57 % de su límite y el historial conservó las dos ejecuciones de validación y las dos de 2019 de las fases anteriores. No había ejecuciones activas. Se mantuvieron los umbrales de [operación](operacion.md) y se comenzó con escritura deshabilitada. [Preflight](evidencia/fase_2_4/preflight.json).

La cuenta académica y el rol de servicio pasaron el control de contexto del conector. Una sesión de lectura constató 2.000 obligaciones, 3.229 movimientos, la OBT con 2.000 filas y el ledger original de 2019. El resultado coincide con la Fase 2.3, incluidas las huellas y las marcas de tiempo. [Lectura de 2019](evidencia/fase_2_4/preflight-2019/resultado.json) · [Query IDs](evidencia/fase_2_4/preflight-2019/queries.json) · [Paridad](evidencia/fase_2_4/preflight-2019/paridad.txt).

## Retry automático

Kestra registró el fallo y la recuperación bajo una sola ejecución, `705LCQz6Gyh5XtDwexzbGk`, revisión 6. La prueba armó temporalmente `prueba_retry_habilitada` en `kestra/ingesta.yml` y usó 2019 en modo `validar`. La tarea `retry_controlado` devuelve `EX_TEMPFAIL` (75) cuando el contador de intentos de Kestra es cero. La política constante permite dos intentos con espera configurada de diez segundos. Le siguió la validación de las fuentes de 2019, con el gate cerrado.

| Intento | Inicio en Ecuador | Duración | Resultado |
|---|---|---:|---|
| 1 | 07:17:47,589 | 0,036 s | `FAILED` · `FALLO_TRANSITORIO_PRUEBA_UNICA` |
| 2 | 07:17:58,625 | 0,009 s | `SUCCESS` · `RETRY_KESTRA_RECUPERADO` |

Pasaron 10,999 s entre el fin del primer intento y el inicio del segundo. El padre registró `FAILED → RETRYING → RUNNING → SUCCESS` y duró 15,025 s. Se volvió a desplegar la definición con la prueba deshabilitada. Los resultados y el ledger de 2019 fueron idénticos antes y después de la prueba. [Ejecución e intentos](evidencia/fase_2_4/retry-orquestador-kestra.json) · [Logs](evidencia/fase_2_4/retry-orquestador-logs.json) · [Validación de fuente](evidencia/fase_2_4/retry-orquestador-iteracion-recibos.json) · [Relectura](evidencia/fase_2_4/despues-retry-orquestado/resultado.json) · [Definición segura](evidencia/fase_2_4/flujo-retry-desactivado.json).

El primer YAML recibió HTTP 422 por el tipo `BOOLEAN`. Se corrigió a `BOOL`. Los dos ensayos HTTP siguientes devolvieron 503 y 429, respectivamente. En ambos, Kestra registró la respuesta posterior 200 dentro del mismo intento de la tarea. La tarea aislada con código 75 produjo los dos intentos exigidos. El worker de Snowflake conserva los reintentos internos de transacción para SQLSTATE `40001`, con hasta tres intentos y esperas de uno y dos segundos. [Validación del YAML](evidencia/fase_2_4/validacion-yaml-inicial.txt) · [Ensayo HTTP 503](evidencia/fase_2_4/retry-kestra-logs.json) · [Ensayo HTTP 429](evidencia/fase_2_4/retry-segundo-kestra-logs.json).

## Selección de ventanas y frecuencia

El PSet #2 preparó `backfill_raw_urbano` como flujo explícito de ventanas fiscales con un plan y subflujos seriales. La evidencia académica previa cubría el modo de planificación. La Fase 2.4 conserva la semántica de recuperar ventanas delimitadas, pero toma los años pendientes del ledger y usa inputs anuales de la población congelada. El `Loop` procesa una ventana a la vez y la tarea `verificar` coteja cada incorporación en una sesión de lectura antes de pasar a la siguiente. El gate admite solo la lista autorizada y los IDs de partición son deterministas. [Operación](operacion.md) · [Loop de Kestra](https://kestra.io/docs/workflow-components/tasks/flowable-tasks).

El backfill nativo de Kestra reproduce intervalos del calendario, incluidos intervalos que ya terminaron correctamente. Aquí el calendario habitual hace una comprobación mensual en `validar` y las particiones de negocio son anuales. La recuperación explícita cubre los mismos pasos de selección, ejecución, control y trazabilidad para las ventanas del dataset. El marcador de un intervalo de calendario perdido y las acciones de pausa o reanudación del backfill nativo quedan fuera de este mecanismo. Para reanudar una recuperación se obtiene un inventario nuevo y se concilian las promociones ya confirmadas. [Backfill del scheduler de Kestra](https://kestra.io/docs/workflow-components/triggers/schedule-trigger).

La carga programada de 2020 demuestra el disparo con escritura para una partición nueva. La revisión mensual ordinaria existe para detectar drift de integridad en una población histórica cerrada. La futura cadencia de predicción dependerá de las fechas de decisión y de la latencia del caso de uso. La etiqueta de cada obligación madura a los 91 días de su emisión y permite evaluación desde ese momento. La fase se limita a preparar y comprobar la fuente analítica.

## Ingesta programada de 2020

El ledger previo solo registraba 2019. Se habilitó exclusivamente 2020 y se desplegó la revisión 8 con `demostracion_carga_2020` en `cargar`. La condición aceptaba un único minuto. El horario previsto fue 07:23:00 de Ecuador y Kestra creó `1YnebOsIoQCk61Rb53TJXO` a las 07:23:06,716 del 26 de noviembre. El scheduler registró el vínculo con esa ejecución. Su iteración `3sjtIasOda7p0gLawBOrZu` completó el recorrido en el mismo disparo, con 112,795 s de duración total del padre. [Inventario previo](evidencia/fase_2_4/inventario-antes2020/resultado.json) · [Definición](evidencia/fase_2_4/programada-definicion.json) · [Scheduler](evidencia/fase_2_4/programada-scheduler.json) · [Ejecución](evidencia/fase_2_4/programada-kestra.json).

| Tarea | Estado | Duración |
|---|---|---:|
| `raw` | `SUCCESS` | 38,885 s |
| `dbt_gold` | `SUCCESS` | 35,691 s |
| `spark` | `SUCCESS` | 14,092 s |
| `publicar` | `SUCCESS` | 22,427 s |

Se restauró el calendario habitual y se deshabilitó la escritura tras la ejecución. Una primera copia de evidencia buscó las métricas Spark en el directorio padre. Se corrigió la ruta y se recuperaron los archivos del trabajo original. [Gantt y estados](evidencia/fase_2_4/programada-iteracion.json) · [Artefactos de 2020](evidencia/fase_2_4/artefactos-2020/) · [Muestras de memoria](evidencia/fase_2_4/programada-memoria.json) · [Scheduler restaurado](evidencia/fase_2_4/scheduler-restaurado.json).

La relectura posterior acreditó 2.000 obligaciones y 3.220 movimientos nuevos en cada capa, y 2.000 filas en la OBT de 2020. El ledger enlaza RAW y OBT de 2020 a la ejecución programada. Las 4.000 filas de la OBT acumulada coincidieron por clave en los 20 campos frente a las dos cohortes históricas. Se confirmó el linaje original de 2019, sus huellas y sus 3.229 movimientos. [Relectura acumulada](evidencia/fase_2_4/despues2020/resultado.json) · [Query IDs](evidencia/fase_2_4/despues2020/queries.json) · [Cotejo por clave](evidencia/fase_2_4/aceptacion-2020.json).

## Backfill ejecutado

Tras verificar 2020, un inventario de solo lectura encontró pendientes exactamente 2021, 2022, 2023 y 2024. Esa lista alimentó una sola ejecución `4w46aObHGmlZx010yRfoOQ`, revisión 9. El gate abarcó solo las cuatro ventanas y se activó `verificar_ventanas`. El padre terminó en `SUCCESS` en 7 min 51 s. Cada ventana ejecutó `raw → dbt_gold → spark → publicar → verificar` con los cinco estados en `SUCCESS`. La hora inicial de la tabla corresponde al inicio efectivo de RAW. En cada fila, la relectura terminó antes de que RAW empezara en el año siguiente. [Plan desde el ledger](evidencia/fase_2_4/inventario-backfill/resultado.json) · [Ejecución](evidencia/fase_2_4/backfill-kestra.json) · [Memoria](evidencia/fase_2_4/backfill-memoria.json).

| Ventana fiscal | Iteración | RAW inició · fin de iteración en Ecuador | Obligaciones / movimientos | Relectura con identidad y huellas |
|---|---|---|---:|---|
| 2021 | `2UtFnkhyPfmEANHCoSDaqN` | 07:26:51,488 · 07:28:55,459 | 2.000 / 3.174 | [Resultado](evidencia/fase_2_4/artefactos-2021/bridge/verificar-ventana.json) · [Queries](evidencia/fase_2_4/artefactos-2021/bridge/verificar-queries.json) |
| 2022 | `3SYpSFXZlJv4St16U5HnK1` | 07:28:55,715 · 07:30:50,838 | 2.000 / 3.161 | [Resultado](evidencia/fase_2_4/artefactos-2022/bridge/verificar-ventana.json) · [Queries](evidencia/fase_2_4/artefactos-2022/bridge/verificar-queries.json) |
| 2023 | `1GDp1SrY9BgDuAVALKxHA3` | 07:30:51,560 · 07:32:44,091 | 2.000 / 3.010 | [Resultado](evidencia/fase_2_4/artefactos-2023/bridge/verificar-ventana.json) · [Queries](evidencia/fase_2_4/artefactos-2023/bridge/verificar-queries.json) |
| 2024 | `2aEKAtw2SbZTDsiiZarVcw` | 07:32:44,789 · 07:34:41,565 | 2.000 / 3.194 | [Resultado](evidencia/fase_2_4/artefactos-2024/bridge/verificar-ventana.json) · [Queries](evidencia/fase_2_4/artefactos-2024/bridge/verificar-queries.json) |

Los cinco `dbt build` de la fase completaron ocho modelos y aprobaron nueve pruebas cada uno. El build de 2024 probó las vistas sobre las seis cohortes acumuladas. Los cinco trabajos de Spark informaron 2.000 filas y claves distintas, 20 columnas y cero saldos inválidos. Cada carpeta contiene el manifest y los resultados de dbt, los logs y métricas de Spark, los Query IDs de RAW, Gold y publicación, y sus recibos por separado. [2020](evidencia/fase_2_4/artefactos-2020/) · [2021](evidencia/fase_2_4/artefactos-2021/) · [2022](evidencia/fase_2_4/artefactos-2022/) · [2023](evidencia/fase_2_4/artefactos-2023/) · [2024](evidencia/fase_2_4/artefactos-2024/) · [Resultados dbt sobre la población acumulada](evidencia/fase_2_4/artefactos-2024/bridge/dbt/run_results.json).

## Relectura integral de Snowflake

Una nueva sesión del Bridge leyó el destino con `PSET4_ETL_USER` y `PSET4_ETL_ROLE`, con el gate cerrado. RAW, BRONZE, SILVER y GOLD devolvieron cada uno **12.000 obligaciones y 18.988 movimientos**. Las huellas tipadas coincidieron por capa y año. Las claves de cada hecho eran únicas y los joins Gold conservaron sus conteos. Los tamaños de `DIM_FECHA` y `DIM_CONTEXTO_SINTETICO` coincidieron con los 2.425 días UTC y 36 combinaciones distintos de la fuente. [Relectura completa](evidencia/fase_2_4/poblacion-final/resultado.json) · [Query IDs](evidencia/fase_2_4/poblacion-final/queries.json) · [Parquet relecturado](evidencia/fase_2_4/poblacion-final/obt-snowflake.parquet).

| Cohorte | Obligaciones | Movimientos | Claves OBT | Clase 1 | Clase 0 |
|---|---:|---:|---:|---:|---:|
| 2019 | 2.000 | 3.229 | 2.000 | 1.157 | 843 |
| 2020 | 2.000 | 3.220 | 2.000 | 1.099 | 901 |
| 2021 | 2.000 | 3.174 | 2.000 | 1.098 | 902 |
| 2022 | 2.000 | 3.161 | 2.000 | 1.152 | 848 |
| 2023 | 2.000 | 3.010 | 2.000 | 1.156 | 844 |
| 2024 | 2.000 | 3.194 | 2.000 | 1.203 | 797 |
| **Total** | **12.000** | **18.988** | **12.000** | **6.865** | **5.135** |

El ledger registró seis particiones publicadas. La fila de 2019 conservó identidad, conteos, huellas, marcas de tiempo y el Execution ID original `3CNwWBBbl7qeKB0TrEVklg` en RAW y OBT. La huella v1 de la OBT completa fue `2b7d72b7735e63c83e8763ca131468bf0687c1ec24b100cd969de95064e69c55`. La huella tipada de la relectura fue `7c20cd264356dcea1f7c3718f83451a352740a7bc65d5daf5b7b3ae027d298a5`. [Cotejo y particiones temporales](evidencia/fase_2_4/aceptacion-final.json).

Otra sesión releyó RAW completo y la OBT para calcular directamente sus tres huellas canónicas. Las obligaciones dieron `dc42896f380d67fd6beaa9900cbd3c1d112d20d2a817f4e681fda9c8cfcf327c`, los movimientos `5beaad2eb05356778b27a96e0973845634fa6597c7a542ad621e8bb9b0542769` y la OBT repitió su SHA-256 v1. Los tres valores coincidieron con el manifiesto congelado. [Lecturas canónicas y Query IDs](evidencia/fase_2_4/consultas-captura.json).

El recálculo local por clave cotejó pagos netos, saldos, número de movimientos, disponibilidad y etiquetas. Se observaron 2.499 obligaciones con saldo parcialmente cubierto al día 90, 260 reversos dentro del horizonte, 83 movimientos en el día 90 y 81 en el día 91. No hubo diferencias ni etiquetas inmaduras en la población publicada. En el orden histórico, la OBT conservó las claves y los índices de 9.510 filas de desarrollo, 490 de embargo y 2.000 de hold-out. Los tres folds conservaron las parejas entrenamiento/validación de 3.513/2.000, 5.487/2.000 y 7.514/1.510 filas. [Cotejo temporal y por clave](evidencia/fase_2_4/aceptacion-final.json).

## Cierre operativo

La revisión 9 dejó desactivada la inyección. El scheduler conserva `revision_mensual` en `validar` con 2019, y `demostracion_acotada` deshabilitada. El trigger temporal de 2020 se retiró de la definición activa después de archivar la revisión 8 y su ejecución. Bridge terminó con `PSET4_ENABLE_SNOWFLAKE=0` y `PSET4_WRITE_COHORTS` vacío. Quedaron cero ejecuciones activas en el namespace del proyecto y los cuatro servicios saludables, sin OOM. Se constataron los mismos cinco contenedores históricos detenidos y seis volúmenes conservados. [Scheduler](evidencia/fase_2_4/scheduler-restaurado.json) · [Gate](evidencia/fase_2_4/gate-final.txt) · [Estado final](evidencia/fase_2_4/estado-final.json).

Kestra llegó como máximo muestreado a 81,23 % durante la demostración programada y 81,26 % durante el backfill. Windows conservó al menos 5,390 GiB durante el backfill. La muestra final dio 81,16 % en Kestra y 5,034 GiB libres en Windows. Los umbrales se mantuvieron durante la ejecución. [Programada](evidencia/fase_2_4/programada-memoria.json) · [Backfill](evidencia/fase_2_4/backfill-memoria.json).

## Las siete observaciones del PSet #2

| Observación | Corrección ejecutada y archivos | Evidencia y estado | Limitación o pendiente |
|---|---|---|---|
| Kestra · 4 | Retry de tarea, trigger temporal con escritura y recuperación serial desde inventario. `kestra/ingesta.yml`, `infra/prepare_schedule.py`, `ingesta/verificar_snowflake.py`. | Verificados dos intentos del retry, cuatro tareas de la carga programada y cuatro ventanas con relectura. [Retry](evidencia/fase_2_4/retry-orquestador-kestra.json) · [Calendario](evidencia/fase_2_4/programada-kestra.json) · [Backfill](evidencia/fase_2_4/backfill-kestra.json). | Quedan fuera las acciones del backfill nativo y una interrupción deliberada a mitad de la recuperación. |
| Calidad · 8 | Contrato tipado, conciliación por capas y negativos aislados. `src/contrato_datos.py`, `dbt/tests/`, `tests/test_calidad_negativa.py`. | Verificados 19 casos locales, nueve controles dbt y conservación por cohorte y capa. [Pruebas](evidencia/fase_2_4/pruebas-locales.log) · [Relectura](evidencia/fase_2_4/poblacion-final/resultado.json). | Los catálogos documentales municipales carecen de correspondencia con las categorías sintéticas. |
| dbt · 7,5 | Vistas acumulativas y controles de grano, integridad y conciliación. `dbt/models/`, `dbt/tests/`, `ingesta/worker.py`. | Cinco builds reales con ocho modelos y nueve pruebas aprobadas en cada uno, incluido el de población completa. [Build acumulado](evidencia/fase_2_4/artefactos-2024/bridge/dbt/run_results.json). | La reinstalación de todas las dependencias en un host nuevo queda por reproducir. |
| Esquema estrella · 6,5 | Grano, relaciones, cardinalidades, roles de fecha y contexto. `dbt/models/gold/`, `docs/arquitectura.md`, `docs/diccionario_contexto.md`. | Verificados dos hechos, dos dimensiones y uniones que conservaron el grano. [Modelo](arquitectura.md#esquema-estrella-ejecutado-en-gold) · [Cotejo](evidencia/fase_2_4/aceptacion-final.json). | Las dimensiones representan exclusivamente el dominio sintético. |
| Spark y OBT · 6 | Reconstrucción desde Gold, contrato de 20 columnas, horizonte de 90 días y cotejo por clave. `spark/`, `ingesta/worker.py`, `tests/reconciliar_aceptacion.py`. | OBT publicada con 12.000 claves únicas, cero diferencias y hold-out intacto. [Cotejo](evidencia/fase_2_4/aceptacion-final.json) · [Métricas de la última cohorte](evidencia/fase_2_4/artefactos-2024/spark/spark_metrics.json). | Modelado y evaluación predictiva quedan para su fase. |
| Infraestructura · 5 | Ejecución Linux, gate por cohorte, red privada, lectura con rol de servicio y vigilancia de memoria. `docker-compose.yml`, `infra/`, `snowflake/`. | Servicios saludables, escritura cerrada y recursos históricos conservados. [Preflight](evidencia/fase_2_4/preflight.json) · [Estado final](evidencia/fase_2_4/estado-final.json). | El aprovisionamiento en un destino limpio quedó fuera de la ejecución de esta fase. |
| Documento técnico · 6 | Frecuencias justificadas, arquitectura y trazabilidad del volumen observado. `docs/fase_2_4.md`, `docs/arquitectura.md`, `docs/cambios.md`. | Informe y artefactos enlazados con evidencias de trigger, secuencia, tiempos y Snowflake. [Registro](cambios.md). | Quedan pendientes las capturas auténticas y el documento académico final. |

## Capturas auténticas

1. Abre la [ejecución de retry](http://127.0.0.1:8085/ui/main/executions/pset4.sintetico/ingesta/705LCQz6Gyh5XtDwexzbGk). En **Overview** captura el Execution ID, la revisión 6 y el estado final. En **Gantt → retry_controlado** muestra los dos intentos. En **Logs** filtra la tarea y captura el código 75 y `RETRY_KESTRA_RECUPERADO`.
2. Abre la [carga programada](http://127.0.0.1:8085/ui/main/executions/pset4.sintetico/ingesta/1YnebOsIoQCk61Rb53TJXO). En **Overview** encuadra el trigger, el Execution ID, la revisión 8, los inputs y la hora efectiva. En **Revisions** del flujo abre la revisión 8 y encuadra el minuto UTC de `when` y el modo `cargar`. En **Gantt → periodos → Iterations** selecciona `3sjtIasOda7p0gLawBOrZu` y captura las cuatro tareas exitosas.
3. Abre [backfill](http://127.0.0.1:8085/ui/main/executions/pset4.sintetico/ingesta/4w46aObHGmlZx010yRfoOQ). Encuadra en **Overview** `cohortes=[2021,2022,2023,2024]`, `verificar_ventanas=true` y el estado. En **Gantt → periodos → Iterations** muestra los cinco pasos de cada ventana. Usa el inicio efectivo de `raw` y el final de `verificar` para mostrar el orden. En **Input/Output** de `verificar` muestra partición, conteos y huellas.
4. Abre **Flows → pset4.sintetico → ingesta → Triggers** y captura la revisión mensual activa y la demostración base deshabilitada. [Guía de ejecuciones de Kestra](https://kestra.io/docs/ui/executions).
5. En un worksheet de Snowsight en la cuenta académica ejecuta las cuatro consultas de [04_validacion_integral.sql](../snowflake/04_validacion_integral.sql). Captura por separado los conteos y claves por capa y año, las seis filas del ledger con el linaje y las huellas, las clases de la OBT con su fila `TOTAL` y las 20 columnas con sus tipos.
6. En **Monitoring → Query History** filtra por `PSET4_ETL_USER`, warehouse `PSET4_ETL_WH` y el intervalo de 07:23 a 07:40 de Ecuador del 26 de noviembre de 2026. Busca los `COMMIT` y los Query IDs de lectura de las tablas siguientes. [Guía de Snowsight](https://docs.snowflake.com/en/user-guide/ui-snowsight-activity).

| Cohorte | `COMMIT` de RAW | `COMMIT` de OBT |
|---|---|---|
| 2020 | `01c8ab47-010a-1f23-0013-16ae000ba07a` | `01c8ab48-010a-1edd-0013-16ae000bc096` |
| 2021 | `01c8ab4b-010a-1cc5-0013-16ae000b2422` | `01c8ab4c-010a-1f23-0013-16ae000ba11e` |
| 2022 | `01c8ab4d-010a-1f31-0013-16ae000b9182` | `01c8ab4e-010a-1f31-0013-16ae000b91b2` |
| 2023 | `01c8ab4f-010a-1f31-0013-16ae000b91de` | `01c8ab50-010a-1edd-0013-16ae000bc1b2` |
| 2024 | `01c8ab51-010a-1f23-0013-16ae000ba216` | `01c8ab52-010a-1f23-0013-16ae000ba24e` |

| Lectura de captura ya ejecutada | Query ID | Filas |
|---|---|---:|
| Conteos y claves por capa y año | `01c8ab54-010a-1f57-0013-16ae000bb246` | 24 |
| Ledger | `01c8ab54-010a-1eb7-0013-16ae000b6372` | 6 |
| Clases por año y total | `01c8ab54-010a-1f31-0013-16ae000b92b2` | 7 |
| Tipos y columnas de la OBT | `01c8ab54-010a-1f57-0013-16ae000bb24a` | 20 |

Las consultas ya se comprobaron en una sesión independiente con escritura cerrada. Las capturas gráficas quedan pendientes de toma. [Resultados auténticos](evidencia/fase_2_4/consultas-captura.json).

## Archivos de la fase

- Orquestación y verificación en `kestra/ingesta.yml`, `infra/prepare_schedule.py`, `ingesta/worker.py` e `ingesta/verificar_snowflake.py`.
- Aceptación, casos negativos y capturas en `tests/reconciliar_aceptacion.py`, `tests/test_calidad_negativa.py`, `tests/test_contrato.py` y `snowflake/04_validacion_integral.sql`.
- Operación, arquitectura, diccionario y cambios en `docs/`. JSON, Parquet, logs y manifests auténticos en [evidencia/fase_2_4](evidencia/fase_2_4/).

## Calidad y casos negativos aislados

Las nueve pruebas de dbt cubren siete controles genéricos de nulos y unicidad de claves, la prueba multirregla `calidad_y_grano` y la prueba `conciliacion_capas`. La validación de fuente aporta formato de IDs, precisión decimal, signos, ventanas y saldo acumulado. La publicación recalcula la regla temporal y la aceptación contrasta la OBT descargada fila por fila. Los catálogos documentales municipales y la semántica de fuentes reales quedan fuera del dominio sintético. [Correspondencia con PSet #2](calidad_fase_2_3.md).

| Caso aislado | Resultado observado |
|---|---|
| Clave de obligación o de movimiento duplicada | Rechazada con `CLAVE_OBLIGACION` o `CLAVE_MOVIMIENTO`. |
| Movimiento huérfano | Rechazado con `CLAVE_MOVIMIENTO`. `conciliacion_capas` controla además huérfanos de RAW que desaparecerían en el join de Bronze. |
| Fecha de emisión obligatoria nula | Rechazada con `NULO_NO_PERMITIDO`. |
| Importe fraccionario, negativo o superior al total | Rechazado por precisión decimal o por importe de obligación. |
| Uso o tipo de evento desconocido | Rechazado con `CATEGORIA`. |
| Pago negativo, reverso positivo o administrativo con importe | Rechazado con `SIGNO_EVENTO`. |
| Fecha previa, simultánea a la emisión, posterior al tope o fiscalmente inconsistente | Rechazada por ventana de evento o cohorte de emisión. |
| Etiqueta inmadura | Valor nulo en el día 90 y etiqueta disponible al comenzar el día 91. |
| Pago parcial y reverso | Una obligación de 1.000 centavos quedó con pago neto de 250, saldo de 750 y clase 1. El movimiento del día 91 figuró en el conteo. El sobrepago y el reverso que excedía el pago acumulado se rechazaron. |

Pasaron 19 pruebas locales, incluidas 10 nuevas. Los casos negativos usaron Arrow y SQLite en memoria con el código versionado de validación o la consulta de OBT. Las pruebas negativas se ejecutaron fuera de Snowflake. [Pruebas](../tests/test_calidad_negativa.py) · [Salida auténtica](evidencia/fase_2_4/pruebas-locales.log).
