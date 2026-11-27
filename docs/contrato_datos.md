# Contratos de datos y tiempo

`config/contrato_v1.json` fija orden, tipos, nulabilidad, claves y categorías. El manifiesto original identifica `SYNTHETIC`, `mc-eventos-v1`, semilla `20261117`, 2019–2024, 2.000 obligaciones por cohorte y corte `2025-12-31T00:00:00Z`. Por convención v1, todas las fechas se representan a medianoche UTC, incluido el último día de observación.

| Tipo lógico | Snowflake | PyArrow | Spark |
|---|---|---|---|
| Texto | VARCHAR | string | string |
| Entero en rango de 64 bits | NUMBER(38,0) | int64 | bigint |
| Importe o área | NUMBER(16,2) | decimal128(16,2) | decimal(16,2) |
| Instante de día UTC | TIMESTAMP_TZ(6) | timestamp[us, tz=UTC] | timestamp con sesión UTC y Parquet TIMESTAMP_MICROS |
| Fecha de dimensión | DATE | date32 cuando se transfiera una fecha | date |

## Columnas y claves

- **Raw OBLIGACIONES, 15 campos.** `LOTE_ID`, `OBLIGACION_ID`, `ANIO_FISCAL`, `FECHA_EMISION_DECLARADA`, `TOTAL_CENT`, `IMPORTE_PRINCIPAL`, `TOTAL_OBLIGACION_DECLARADO`, `AVALUO_SIMULADO`, `AREA_M2`, `ZONA_SIMULADA`, `USO_PREDIO`, `CANAL_NOTIFICACION`, `PLAZO_DIAS_SIMULADO`, `DATA_CLASSIFICATION`, `GENERATOR_VERSION`. Grano y PK `(LOTE_ID, OBLIGACION_ID)`. Nulos permitidos en área y canal.
- **Raw MOVIMIENTOS, seis campos.** `LOTE_ID`, `OBLIGACION_ID`, `MOVIMIENTO_ID`, `FECHA_EVENTO`, `IMPORTE_CENT`, `TIPO_EVENTO`. La PK declarada en RAW es `(LOTE_ID, OBLIGACION_ID, MOVIMIENTO_ID)`. El contrato comprueba también la unicidad de `(LOTE_ID, MOVIMIENTO_ID)`, clave lógica de `GOLD.FCT_MOVIMIENTOS`. La FK a la obligación es `(LOTE_ID, OBLIGACION_ID)`. La clasificación se hereda de la obligación validada. Las seis columnas son obligatorias.
- **OBT, 20 campos.** Las 15 columnas de obligaciones más `PAGADO_90_CENT`, `SALDO_90_CENT`, `LABEL_AVAILABLE_AT`, `TARGET_NO_PAGADA_90D` y `N_MOVIMIENTOS`. Misma PK de obligación. Se conserva el área y canal nulos y se añade la etiqueta nula mientras madura.

El entero `TOTAL_CENT` es autoritativo y coincide con `TOTAL_OBLIGACION_DECLARADO × 100`. El centavo de un evento lleva signo, y su representación Gold `IMPORTE_DECIMAL` equivale a centavos divididos para 100, a escala 2. Los archivos históricos usan `double` para importes de emisión y área. El lector comprueba primero SHA-256 exacto y huella histórica, representa el valor de origen en base diez y exige escala 2 sin pérdida. Después solo admite decimales exactos en el puente. El catálogo de zonas, usos, canales y plazos está en el [diccionario](diccionario_contexto.md).

La identidad de origen es el UUID `e614c2aa-fa87-553b-940f-9fdd6a5278a4`, común a las seis cohortes. `PARTITION_ID` es el SHA-256 de una secuencia canónica con versión de contrato y generador, lote original, huellas históricas de las dos fuentes, inicio incluido, fin excluido y cierre de observación. Cada cohorte se define por la **emisión** de la obligación. Los eventos se incluyen por su FK aunque su fecha de evento caiga en otro año. Los IDs de Kestra identifican intentos y artefactos, y se registran fuera de las tres relaciones de contrato.

## Target y maduración

Se suman los eventos válidos hasta el menor entre emisión + 90 días inclusive y corte de observación. Los tipos son `PAGO` (centavos > 0), `REVERSO` (centavos < 0) y `ADMINISTRATIVO` (cero). El saldo es total menos pago neto. Para una fecha de observación desde emisión + 91, saldo positivo da 1 y saldo cero da 0. Antes de esa fecha el target es nulo. `N_MOVIMIENTOS` cuenta todos los eventos observados asociados a la obligación, incluido el día 91 y los administrativos. Una obligación sin movimientos obtiene pago neto y conteo cero.

## Features y embargo

| Feature | Transformación disponible al emitir |
|---|---|
| `LOG_IMPORTE_EMISION` | `log1p(TOTAL_OBLIGACION_DECLARADO)` |
| `LOG_AREA_M2` | `log1p(AREA_M2)` con nulo conservado |
| `PLAZO_DIAS_SIMULADO` | Plazo de la fuente |
| `MES_EMISION_SIN` | `sin(2π × mes UTC / 12)` |
| `MES_EMISION_COS` | `cos(2π × mes UTC / 12)` |
| `ZONA_SIMULADA` | Zona de la fuente |
| `USO_PREDIO` | Uso de la fuente |
| `CANAL_NOTIFICACION` | Canal de la fuente con nulo conservado |

Se excluyen target, disponibilidad del label, conteo de eventos, pagos, saldos, estados y agregados retrospectivos, IDs, lote, año crudo, metadatos, principal y avalúo. La imputación, el escalado y la codificación se ajustan dentro de cada entrenamiento en la futura fase de ML.

`data/synthetic_v1/partitions.json` conserva claves ordenadas e índices. El corte es **2024-01-01 UTC**. Para desarrollo tanto emisión como disponibilidad del label deben ser estrictamente anteriores al corte. Quedan 9.510 en desarrollo, 2.000 en hold-out y 490 en embargo. En cada fold se exige la misma madurez estricta respecto del inicio de la ventana de validación. Ventanas 2021, 2022 y 2023 con tamaños 3.513/2.000, 5.487/2.000 y 7.514/1.510. La tercera validación se toma dentro del desarrollo elegible. Las 490 filas embargadas se conservan en la OBT.

El hold-out de 2024 queda congelado como referencia histórica. Las nuevas decisiones de selección deberán usar desarrollo y validación temporal. La simulación de producción priorizará cohortes sintéticas posteriores e independientes, con manifiesto propio y evaluación de etiquetas únicamente al madurar.
