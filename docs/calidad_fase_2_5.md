# Calidad de datos · población completa

El diagnóstico volvió a leer la fuente congelada, el Parquet relecturado de Snowflake y el resultado de las cuatro capas. El cálculo local contrastó cada clave con la referencia, recalculó saldo y etiqueta y comprobó el hold-out y los folds. Las métricas de Snowflake proceden de la relectura archivada de la Fase 2.4. [Diagnóstico reproducible](evidencia/fase_2_5/diagnostico-calidad.json).

| Dimensión | Resultado comprobado | Decisión |
|---|---|---|
| Completitud | Cero nulos en campos obligatorios. En obligaciones y OBT, 438 valores de `AREA_M2` nulos (3,65 %) y 231 de `CANAL_NOTIFICACION` (1,925 %). Los movimientos no tienen nulos. | Conservar faltantes deliberados. La imputación, si aplica, pertenece al entrenamiento futuro y a su partición. |
| Unicidad | 12.000 claves de obligación y OBT. Los 18.988 movimientos son únicos tanto por la PK declarada de RAW como por la clave lógica de Gold. | Rechazar duplicados y mantener una fila OBT por obligación. |
| Integridad referencial | Cero movimientos huérfanos. 9.304 obligaciones tienen movimientos y 2.696 no tienen ninguno. La relectura Gold conservó 2.425 fechas y 36 contextos y mantuvo los conteos de ambos hechos. | Vincular movimientos por lote y obligación. Conservar obligaciones sin eventos con pago neto y conteo cero. |
| Precisión decimal | Cero valores fuera de escala o precisión `DECIMAL(16,2)` en los cuatro atributos decimales de obligaciones y OBT. Cero diferencias entre `TOTAL_CENT` y el total declarado × 100. | Conservar el entero de centavos como valor autoritativo. Validar equivalencia al calcular el importe decimal de Gold. |
| Consistencia | RAW, Bronze, Silver y Gold conservaron 12.000 obligaciones y 18.988 movimientos, con las huellas conciliadas. La OBT dio cero diferencias por clave y preservó las tres huellas canónicas. | Detener la promoción ante diferencias. Mantener el fixture histórico para aceptación. |
| Validez temporal y signos | Cero emisiones fuera del año fiscal, movimientos fuera de ventana, timestamps fuera de medianoche UTC, signos inválidos o saldos acumulados fuera de rango. Hubo 18.349 pagos, 457 reversos y 182 administrativos. | Atribuir cada movimiento a la cohorte de emisión. Conservar el signo de cada tipo y aplicar el corte de observación. |
| Saldos y etiquetas | Los **66.159.952 centavos** de obligación se concilian con **34.830.461** pagados al día 90 y **31.329.491** de saldo. La OBT suma **18.988 movimientos**. El recálculo por clave incluye 2.499 obligaciones con pago parcial, 260 reversos dentro del horizonte, 83 movimientos el día 90 y 81 el día 91. Hubo 6.865 etiquetas 1, 5.135 etiquetas 0 y cero inmaduras. | Incluir el día 90 en el pago neto. El día 91 marca la disponibilidad de la etiqueta y sus eventos cuentan para el total de movimientos, fuera del pago de los primeros 90 días. |

## Responsabilidades por capa

| Capa | Controles |
|---|---|
| Fuente y staging de carga | Comprobar la procedencia y el manifiesto, tipos, nulos obligatorios, categorías, identificadores, signos y límites temporales. El staging temporal de Snowflake mantiene la huella antes de promover a RAW. |
| RAW | Confirmar claves y ausencia de colisiones, relectura después de promover y ledger de conteos, huellas y linaje por cohorte. El DDL protege campos obligatorios. |
| Bronze | Proyectar lotes confirmados y preservar campos. El test de conciliación detecta huérfanos RAW que podrían desaparecer en las uniones. |
| Silver | Calcular roles de fecha UTC y clave de contexto. Detectar pérdidas de filas por capa. Conservar decimales y faltantes permitidos. |
| Gold | Declarar grano lógico, comprobar uniones y atributos, y verificar por huella la salida destinada a Spark. |
| Spark, publicación y relectura | Calcular desde Gold el pago al día 90, saldo, conteo y maduración. Comprobar el grano de la OBT, cotejar el Parquet publicado y reconciliar las 20 columnas y el linaje. |

La fuente sintética no requiere sustituir identificadores, imputar faltantes deliberados o interpretar códigos de un sistema municipal. `F`, `A`, `AB` y `FA` quedan fuera de este contrato.

## Cobertura de las nueve pruebas dbt

| Prueba | Regla | Evidencia y límite |
|---|---|---|
| `unique` y `not_null` de `DIM_FECHA.FECHA_KEY` | Una fecha UTC por clave sin nulos. | Dos pruebas de integración en cada build histórico. |
| `unique` y `not_null` de `DIM_CONTEXTO_SINTETICO.CONTEXTO_KEY` | Un contexto por clave sin nulos en la clave. El canal puede ser nulo. | Dos pruebas de integración en cada build histórico. El control válido con canal nulo se probó también mediante CTE. |
| `not_null` de `FCT_OBLIGACIONES.FECHA_EMISION_KEY` y `CONTEXTO_KEY` | Obligación con fecha y contexto. | Dos pruebas de integración históricas. La prueba SQL singular detecta una dimensión ausente. |
| `not_null` de `FCT_MOVIMIENTOS.FECHA_EVENTO_KEY` | Movimiento con fecha propia. | Prueba de integración histórica. El caso CTE de fecha inválida ejercitó la condición SQL singular, y el fixture local probó los extremos de ventana. |
| `calidad_y_grano` | Claves de ambos hechos, relaciones, categorías, importes, escala, fechas y signos. | Las CTE ejecutaron las mismas expresiones SQL sobre constantes aisladas. La versión inicial omitió clasificación o tipo de evento nulos. Se corrigieron esas condiciones. |
| `conciliacion_capas` | Huérfanos RAW, discrepancias de ledger y pérdidas entre capas. | CTE con control válido y tres casos negativos detectados. |

Las **19 pruebas locales previas** comprueban contrato y guardas de aplicación, diez casos negativos aislados y semántica temporal en Python o SQLite. Cuatro pruebas adicionales usan un ledger SQLite con escritura deshabilitada durante la recuperación. Las **15 comprobaciones SQL** de esta fase incluyen dos controles válidos y trece negativos. Sustituyen únicamente las referencias dbt por CTE de constantes y ejecutan `WITH … SELECT` en Snowflake. Al comienzo coincidieron 13 y se detectaron dos falsos negativos. Tras la corrección coincidieron las 15. Los manifiestos de la Fase 2.4 conservan el SQL histórico. El resultado actual de las CTE no equivale a un nuevo `dbt build` sobre la población ni al ensayo negativo de las siete pruebas genéricas. [Casos originales](evidencia/fase_2_5/negativos-snowflake-original.json) · [Cotejo corregido y Query IDs](evidencia/fase_2_5/negativos-snowflake-corregido.json) · [Suite aislada](evidencia/fase_2_5/pruebas-linux-corregidas.log).
