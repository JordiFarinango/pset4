# PSet #4 · Fase 2.3 · primera cohorte 2019

**Resultado verificado.** Las dos ejecuciones de 2019 terminaron en `SUCCESS`. Se publicaron 2.000 filas en la OBT. La comparación de las dos relecturas confirmó 2.000 claves únicas, igualdad de las 20 columnas con la referencia histórica y persistencia de la misma fila del ledger. El 26 de noviembre de 2026 se recuperaron y verificaron las evidencias existentes. La comprobación de cierre se hizo localmente, con cero cargas adicionales.

El aprovisionamiento en Snowsight devolvió `PSET4_BOOTSTRAP_OK` y `PSET4_IDENTIDAD_OK` para la cuenta académica `XSDIWIV-XZ59673`, localizador `FA37285`. El Bridge autenticó de forma independiente a `PSET4_ETL_USER` con `PSET4_ETL_ROLE`. La primera lectura verificó los cinco esquemas, las tablas y los permisos declarados. RAW, OBT y el ledger tenían cero filas. [Evidencia académica](evidencias.md).

## Preparación inicial

- PostgreSQL, Kestra, Bridge y Spark quedaron saludables. Se verificaron los límites configurados y los cinco contenedores históricos detenidos, con sus seis volúmenes presentes. El host disponía de 3,554 GiB de RAM y 1.009,887 GiB de disco en el proyecto. Docker expuso 12 CPU y 9,647 GiB asignados. Kestra marcó 84,73 % y 84,75 % de memoria en las dos muestras. [Evidencia académica](evidencias.md).
- Kestra mostró cero ejecuciones activas y la revisión 3 con el calendario mensual en `validar`. Se reconstruyeron y verificaron Bridge y Spark con los cambios de evidencia. Bridge admite escritura solo si se habilita explícitamente y la cohorte figura en `PSET4_WRITE_COHORTS`. El montaje de credenciales sigue ausente de Spark.
- Se revisaron los tres scripts Snowflake. El bootstrap comprueba identificador y localizador de cuenta y detecta colisiones de nombres antes de crear objetos. El script de identidad usa un usuario de servicio con el rol específico del PSet #4 y la clave pública proporcionada.
- Se prepararon logs y métricas de Spark, retención de `manifest.json` y `run_results.json`, Query IDs sin SQL ni parámetros y un verificador en una sesión independiente. Las nueve pruebas unitarias pasaron. `dbt parse` reconoció 8 modelos y 9 pruebas tras añadir la conciliación de capas. [Revisión de cobertura](calidad_fase_2_3.md).

## Intentos de autenticación

El primer preflight falló al descifrar en Linux la clave cifrada en Windows. Se recifró con una frase grabada con salto de línea LF, conservando la misma clave pública. La clave PKCS#8 de 3072 bits se descifró correctamente dentro de Bridge. El siguiente intento alcanzó Snowflake y recibió el código `390144`, antes de obtener una sesión o un Query ID. El usuario confirmó después que los scripts administrativos aún estaban por ejecutar. [diagnóstico de autenticación por claves de Snowflake](https://docs.snowflake.com/en/user-guide/key-pair-auth-troubleshooting).

## Ejecuciones integrales en Kestra

Ambas ejecuciones usaron `pset4.sintetico.ingesta`, revisión 3, con `modo=cargar` y `cohortes=[2019]`. Cada una avanzó automáticamente desde RAW hasta la publicación. Las horas de inicio corresponden al 25 de noviembre de 2026 en Ecuador. Los archivos de ejecución contienen los tiempos de inicio y fin de las cuatro tareas y sus recibos HTTP.

| Carga | Execution ID | Inicio | Duración total | Estado |
|---|---|---|---:|---|
| Primera | `3CNwWBBbl7qeKB0TrEVklg` | 22:46:31 | 103,64 s | `SUCCESS` |
| Repetición | `67HmMdvaYQ7ZnTUs9Pzodh` | 22:49:31 | 67,56 s | `SUCCESS` |

| Tarea | Primera | Repetición |
|---|---:|---:|
| `raw` | `SUCCESS` · 32,59 s | `SUCCESS` · 9,57 s |
| `dbt_gold` | `SUCCESS` · 33,08 s | `SUCCESS` · 31,28 s |
| `spark` | `SUCCESS` · 14,91 s | `SUCCESS` · 15,80 s |
| `publicar` | `SUCCESS` · 21,84 s | `SUCCESS` · 9,85 s |

## Objetos, conteos y calidad

El destino verificado `PSET4_SINTETICO` contiene cinco esquemas. Se utilizó staging temporal de sesión al insertar. El pipeline utilizó `PSET4_ETL_ROLE` con `USAGE` del warehouse y los esquemas autorizados, lectura e inserción en las tablas de datos, actualización del control y del ledger, y creación de vistas en BRONZE, SILVER y GOLD. [Evidencia académica](evidencias.md).

| Esquema | Objetos verificados |
|---|---|
| RAW | `OBLIGACIONES`, `MOVIMIENTOS`, `CONTROL_DESTINO`, `LEDGER_PARTICIONES` |
| BRONZE | `BR_OBLIGACIONES`, `BR_MOVIMIENTOS` |
| SILVER | `SL_OBLIGACIONES`, `SL_MOVIMIENTOS` |
| GOLD | `FCT_OBLIGACIONES`, `FCT_MOVIMIENTOS`, `DIM_FECHA`, `DIM_CONTEXTO_SINTETICO` |
| OBT | `OBT_PREDIAL` |

| Relación | Tras la primera carga | Tras la repetición |
|---|---:|---:|
| RAW obligaciones / movimientos | 2.000 / 3.229 | 2.000 / 3.229 |
| BRONZE obligaciones / movimientos | 2.000 / 3.229 | 2.000 / 3.229 |
| SILVER obligaciones / movimientos | 2.000 / 3.229 | 2.000 / 3.229 |
| GOLD hechos de obligaciones / movimientos | 2.000 / 3.229 | 2.000 / 3.229 |
| GOLD fechas / contextos | 615 / 35 | 615 / 35 |
| OBT filas / claves distintas | 2.000 / 2.000 | 2.000 / 2.000 |
| Ledger particiones | 1 | 1 |

En ambos `dbt build` terminaron correctamente los **8 modelos** y pasaron las **9 pruebas**, incluidas `calidad_y_grano` y `conciliacion_capas`. Los builds duraron 11,71 y 10,55 s, respectivamente. La relectura comparó las huellas completas de obligaciones y movimientos en cada capa contra la fuente de grano único. Spark procesó los Parquet de Gold, generó 2.000 filas únicas de 20 columnas y reportó cero saldos inválidos en ambos trabajos. [Cobertura](calidad_fase_2_3.md).

| Evidencia | Primera | Repetición |
|---|---|---|
| dbt | [Evidencia académica](evidencias.md) | [Evidencia académica](evidencias.md) |
| Spark | [Evidencia académica](evidencias.md) | [Evidencia académica](evidencias.md) |
| Snowflake | [Evidencia académica](evidencias.md) | [Evidencia académica](evidencias.md) |
| Relectura independiente | [Evidencia académica](evidencias.md) | [Evidencia académica](evidencias.md) |

## Paridad e idempotencia

Las relecturas provinieron de sesiones independientes, con Query IDs distintos. En el cierre se compararon sus Parquet por `(LOTE_ID, OBLIGACION_ID)` entre sí y con la cohorte 2019 del fixture histórico. Se verificaron las 20 columnas en cada una de las 2.000 claves. En ambas se observaron 73 nulos en `AREA_M2`, 44 en `CANAL_NOTIFICACION` y etiquetas completas, con 843 de clase 0 y 1.157 de clase 1. Los decimales y timestamps UTC se conservaron al normalizar el tipo.

Se comprobaron 2.000 claves distintas de obligaciones y 3.229 de movimientos en la fuente. Las huellas de cada capa coincidieron con esa fuente en ambas relecturas. Se recalcularon localmente por clave el pago neto hasta el día 90, el saldo, el número de movimientos, la fecha de disponibilidad y la etiqueta. Hubo 17 movimientos con importe distinto de cero en el día 90 y 14 en el día 91. El cotejo contra cada Parquet de Snowflake dio cero diferencias en las 2.000 obligaciones.

| Huella | Valor común antes y después |
|---|---|
| Obligaciones tipadas | `4929fc28c4b0012f5ef995c4b3eac8d7251ef65262668044200236da0ff46be8` |
| Movimientos tipados | `55ef9fabd03392e65007e257a95847b309d88153ccd241b5ae163430d37ffa4e` |
| OBT tipada | `965802b22588c454924c2c7db26af2e74fd1548882c8e1f605d40b6e24b57493` |
| OBT normalizada, huella histórica v1 de 2019 | `af3ffcd069df1b3da79d8a3a7d04ceb0df0d6886607027e28fd8a04b0b636ad6` |

La repetición devolvió `reutilizado=true` en RAW y OBT. Ambas relecturas registraron una sola fila de ledger para la misma partición, con los IDs y las fechas de la primera promoción intactos. La auditoría de la repetición muestra cero `INSERT` en RAW y OBT. Cada promoción volvió a usar su bloqueo transaccional y dbt ejecutó sus vistas y pruebas otra vez. [Conciliación de cierre](evidencia/fase_2_3/idempotencia.json).

## Memoria y estado final

Durante las cargas, el máximo muestreado de Kestra fue 75,19 % en la primera y 75,78 % en la repetición. El máximo conjunto de los cuatro servicios en una muestra fue 1.694,18 MiB y el mínimo disponible de Windows fue 2.476,0 MiB. Al reanudar se observaron los cuatro contenedores saludables, sin OOM, 3,321 GiB libres en Windows y Kestra al 76,19 %. Se confirmó el historial, cero ejecuciones activas, calendario en `validar` y el gate de escritura cerrado. [Evidencia académica](evidencias.md).

## Alcance de cierre

Se revisaron `docker-compose.yml` con el ajuste de heap y los límites conservados, `snowflake/03_verificacion.sql` como guía de consultas de lectura y este informe. El cierre actualizó el informe, `docs/cambios.md` y las dos evidencias consolidadas de estado e idempotencia. Las capturas gráficas quedan pendientes de toma. El backfill de otras cohortes, la ingesta programada con escritura y la prueba de recuperación ante un fallo transitorio quedan fuera del cierre de 2019.
