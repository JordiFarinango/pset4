# Orquestación y persistencia

![Arquitectura de extremo a extremo](arquitectura.png)

![Modelo dimensional y grano](modelo_dimensional.png)


```mermaid
flowchart LR
    F[Obligaciones y movimientos v1] --> B[Ejecutor Linux bridge]
    K[Kestra] -->|POST /raw| B
    K -->|POST /dbt-export| B
    K -->|POST /spark| S[Ejecutor Linux Spark]
    K -->|POST /publish| B
    K -->|POST /verify-window en backfill| B
    P[(PostgreSQL)] --- K
    B -->|promoción Raw y dbt| W[(Snowflake RAW / BRONZE / SILVER / GOLD / OBT)]
    W -->|Gold reconciliado| B
    B -->|Parquet tipado y recibo Gold| S
    S -->|Parquet OBT y recibo Spark| B
    B -->|staging, relectura y promoción OBT| W
```

## Protocolo

Kestra ejecuta `pset4.sintetico.ingesta` con cola de una ejecución y un `Loop` secuencial. Cada cohorte tiene una secuencia HTTP síncrona. El único cuerpo permitido contiene `ejecucion`, `cohorte` y `modo`. Los servidores seleccionan funciones fijas y validan la forma de los datos. La solicitud no permite indicar archivos, SQL, rutas o ejecutables.

| Tarea | Petición y condición | Resultado que recibe Kestra |
|---|---|---|
| Raw | `POST http://bridge:8090/raw` | Identidad, conteos, huellas y estado validado o confirmado. En modo `validar`, comprueba ambas fuentes completas y devuelve el recibo de la cohorte. |
| dbt y exportación | `POST http://bridge:8090/dbt-export`, modo `cargar` | Ejecuta `dbt build` con un hilo para las vistas y pruebas. Relee los hechos y dimensiones Gold de la cohorte, confirma igualdad con Raw y escribe los dos Parquet. Devuelve los resultados dbt y SHA-256 de archivos. |
| Spark | `POST http://spark:8090/spark`, modo `cargar` | Verifica el recibo y los archivos Gold. Lanza `spark-submit --master local[1]` con límite de 240 s. Devuelve conteo, identidad y SHA-256 del Parquet de salida. |
| Publicación | `POST http://bridge:8090/publish`, modo `cargar` | Comprueba linaje Gold → Spark, esquema y paridad de contenido mediante la regla histórica aplicada a la fuente. Promueve y relee las filas producidas por Spark. Devuelve huella tipada, huella histórica por cohorte y estado de reutilización. |
| Verificación de ventana | `POST http://bridge:8090/verify-window`, modo `cargar` con `verificar_ventanas` o modo `reconciliar` | Abre una sesión independiente y coteja las cuatro capas, las claves y la OBT con la fuente y el ledger. Conserva recibo y Query IDs antes de pasar al siguiente año. El modo `reconciliar` omite etapas de carga y verifica las publicaciones pendientes entre sus años de entrada. |

Las tareas pasan a la siguiente etapa tras respuesta 2xx. Un fallo definitivo detiene la cohorte y el bucle. Los runners aceptan una etapa a la vez. dbt y Spark tienen límites de 305 y 240 s. Kestra guarda los recibos de salida sin filas ni secretos. Los Parquet se escriben primero en archivos temporales y se reemplazan antes de publicar sus recibos. El directorio de cada etapa usa la ejecución de Kestra y la cohorte. Puertos internos 8090 sin publicación externa. La red privada de Spark solo incluye Spark y Kestra. Spark lee el volumen `gold_exchange` y escribe `spark_exchange`. El puente tiene los permisos inversos y una red de salida propia. El volumen de intercambio se conserva para aceptación hasta la limpieza autorizada de la ejecución.

El puente usa Parquet sin compresión para que el job pueda leer y escribir con `/tmp` montado con `noexec`. El lanzador de Spark ejecuta una tarea local a la vez con un procesador visible para la JVM, GC serial y una partición de shuffle. La validación Spark calcula conjuntamente conteo, grano y saldos inválidos. La prueba de dos filas de la Fase 2.2 mantuvo los límites de Docker y comprobó el recorrido Bridge → Spark → Bridge.

El worker admite hasta tres intentos de transacción para `40001`, con esperas de uno y dos segundos y relectura del ledger. Kestra admite dos intentos en la tarea `raw`, separados por 10 segundos. Este reintento de tarea puede volver a recibir un rechazo determinista. Si se pierde una respuesta HTTP o la confirmación del commit, la promoción comprueba el ledger y vuelve a leer el contenido antes de insertar. La prueba `retry_controlado` usa el estado de intento de Kestra, el modo `validar` y solo 2019. Su interruptor está apagado en el flujo habitual. [Política de retry de Kestra](https://kestra.io/docs/workflow-components/retries).

## Snowflake y estrategia por períodos

El destino fijo es `PSET4_SINTETICO` con esquemas `RAW`, `BRONZE`, `SILVER`, `GOLD` y `OBT`. `snowflake/01_bootstrap.sql` prepara base, tablas, warehouse XS y permisos. `02_identidad.sql` prepara el usuario de servicio para autenticación por par de claves. Los scripts requieren un localizador de cuenta explícito. El runner requiere además cuenta, localizador, usuario, rol, base, warehouse y clasificación esperados. Antes de procesar DML comprueba contexto efectivo, marcador sintético y esquema físico. La escritura requiere modo `cargar`, gate abierto y cohorte incluida en `PSET4_WRITE_COHORTS`.

1. **Staging.** Una tabla temporal por entidad y sesión recibe lotes de hasta 200 filas. El bridge valida nulos, tipos, claves y SHA-256 tipado al releer staging. El aprovisionamiento DDL se mantiene fuera de la transacción de promoción.
2. **Promoción Raw.** Un `UPDATE` a la fila de control serializa las promociones. En la misma transacción se comprueban colisiones de IDs, se agregan las filas a las tablas finales y se registra la partición. La relectura de ambas tablas y sus huellas es condición para el commit.
3. **Capas dbt.** Bronze une Raw con el ledger confirmado. Silver deriva las claves de fecha/contexto y Gold expone la estrella. Se usan vistas sobre todos los períodos confirmados. Así, el modelo relacional puede publicarse de nuevo sin reemplazar los datos de una cohorte previa. Las pruebas de dbt + el cotejo de Gold comprueban conservación, tipos y cardinalidades.
4. **Promoción OBT.** Se inserta la cohorte en una transacción con actualización del ledger y relectura tipada. El ledger registra `PARTITION_ID`, conteos, huellas Raw/Gold/OBT, huella normalizada de OBT por cohorte y ejecuciones. Los hashes Gold coinciden con los de las proyecciones Raw por contrato. Los recibos de Kestra además registran los SHA-256 de los archivos transferidos.
5. **Idempotencia.** Una partición existente se reutiliza si coinciden identidad, conteos, huellas tipadas y relecturas. Si una identidad ya publicada difiere, se aborta. `(LOTE_ID, ANIO_FISCAL)` es el límite de persistencia para esta versión y puede haber múltiples años confirmados conservando cada clave de origen. La huella global v1 se calcula sobre las seis OBT juntas, ordenadas canónicamente. Las huellas de cada cohorte sirven para reintentos y auditoría.
6. **Recuperación después de publicar.** `OBT_AT` indica publicación confirmada. El inventario exige además un recibo válido en `/gold/estado-verificacion` para marcar la partición como verificada. El recibo se escribe atómicamente después de la relectura y sus evidencias. Se liga a `PARTITION_ID`, conteos, huellas RAW, Gold y OBT, y los Execution IDs y timestamps originales. Una interrupción, pérdida del volumen, recibo dañado o cambio de identidad deja la verificación pendiente. `reconciliar` usa solo lecturas y conserva el linaje de la promoción. Las instalaciones sin recibos de la Fase 2.5 consideran pendientes de verificación sus publicaciones previas. Esto no las vuelve a poner en la lista de pendientes de publicación.

La aceptación usa un Parquet histórico fuera de los contenedores y exige igualdad de los 20 valores por clave, incluidos nulos, y de la huella `2b7d72b7735e63c83e8763ca131468bf0687c1ec24b100cd969de95064e69c55`.

## Esquema estrella ejecutado en Gold

```mermaid
erDiagram
    DIM_FECHA ||..o{ FCT_OBLIGACIONES : "fecha de emisión"
    DIM_FECHA ||..o{ FCT_MOVIMIENTOS : "fecha de evento"
    DIM_CONTEXTO_SINTETICO ||..o{ FCT_OBLIGACIONES : "contexto a emisión"
    FCT_OBLIGACIONES ||..o{ FCT_MOVIMIENTOS : "lote y obligación"
    FCT_OBLIGACIONES ||--o| OBT_PREDIAL : "obligación publicada"
    DIM_FECHA {
        date FECHA_KEY PK
    }
    DIM_CONTEXTO_SINTETICO {
        string CONTEXTO_KEY PK
        string ZONA_SIMULADA
        string USO_PREDIO
        string CANAL_NOTIFICACION
    }
    FCT_OBLIGACIONES {
        string LOTE_ID PK
        string OBLIGACION_ID PK
        date FECHA_EMISION_KEY FK
        string CONTEXTO_KEY FK
    }
    FCT_MOVIMIENTOS {
        string LOTE_ID PK, FK
        string MOVIMIENTO_ID PK
        string OBLIGACION_ID FK
        date FECHA_EVENTO_KEY FK
    }
    OBT_PREDIAL {
        string LOTE_ID PK
        string OBLIGACION_ID PK
    }
```

`FCT_OBLIGACIONES` tiene una fila por `(LOTE_ID, OBLIGACION_ID)` y `FCT_MOVIMIENTOS` una por `(LOTE_ID, MOVIMIENTO_ID)`. Cada movimiento referencia la obligación mediante `(LOTE_ID, OBLIGACION_ID)`. `DIM_FECHA` es compartida por ambos hechos, con claves de fecha UTC que desempeñan roles distintos. El contexto se enlaza directamente desde obligaciones y se alcanza desde movimientos por la obligación. Cada obligación confirmada y publicada tiene una fila OBT. Las claves son lógicas y se comprueban en dbt y en las relecturas. [Diccionario de categorías](diccionario_contexto.md).

La PK declarada en RAW movimientos incluye `(LOTE_ID, OBLIGACION_ID, MOVIMIENTO_ID)`. La descripción actual de Gold usa su clave lógica de dos campos. Los manifests de las ejecuciones históricas conservan su descripción original.

La sesión independiente de la Fase 2.4 verificó 12.000 obligaciones, 18.988 movimientos, 2.425 fechas y 36 combinaciones de contexto. Las uniones Gold conservaron el grano y las huellas de los hechos. La OBT publicada conservó 12.000 claves únicas. [Informe y relectura](fase_2_4.md#relectura-integral-de-snowflake).

## Decisiones de procesamiento

El **batch** encaja con una población congelada y cortes fiscales explícitos. Permite confirmar huellas y cerrar un conjunto de observaciones antes de volver a procesarlo. El calendario habitual mensual comprueba disponibilidad e integridad a bajo costo. Las ventanas de reconstrucción agrupan por año de emisión y asignan los movimientos por su clave de obligación, aunque el evento suceda en otro año. Streaming se justificaría si llegaran eventos continuos y una decisión operativa debiera reaccionar antes del siguiente lote. La cadencia futura de predicción depende de la decisión de negocio y la maduración de etiquetas a los 91 días.

El **esquema estrella** sirve para investigar por separado el hecho de obligación y el de movimiento, reutilizar las fechas y contexto, y conciliar volúmenes sin perder granularidad. La **OBT** materializa una fila por obligación con el contrato analítico y la disponibilidad de la etiqueta. Su uso posterior requiere seleccionar solo features disponibles a emisión. Zona, uso y canal tienen definiciones del generador sintético. Los códigos municipales observados `F`, `A`, `AB` y `FA` siguen sin equivalencia atribuida.

Referencias de implementación [HTTP Request de Kestra](https://kestra.io/plugins/core/http/io.kestra.plugin.core.http.request), [Loop de Kestra](https://kestra.io/docs/how-to-guides/loop), [conector Python de Snowflake](https://docs.snowflake.com/en/developer-guide/python-connector/python-connector-api) y [transacciones Snowflake](https://docs.snowflake.com/en/sql-reference/transactions).
