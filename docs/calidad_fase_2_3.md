# Cobertura de calidad para la primera carga

Las ocho pruebas iniciales de dbt comprenden siete pruebas genéricas de unicidad o nulos sobre claves dimensionales y una prueba singular con varios controles. La fase añade `conciliacion_capas.sql`. El control detecta movimientos Raw huérfanos que desaparecerían al pasar por el join de Bronze. También confronta conteos Raw, Bronze, Silver y Gold con el ledger. Este cuadro describe reglas y evidencia esperada, con independencia del resultado de un build.

| Control del PSet #2 consultado | Cobertura equivalente para la fuente sintética |
|---|---|
| `cantidades_por_capa.sql`, `ledger_coincide_variable.sql`, `trazabilidad_lote.sql` | Ledger por `(LOTE_ID, ANIO_FISCAL)`, asociación de movimientos por clave compuesta y conciliación de conteos por capa. La relectura por separado exige una sola partición, la de 2019, y verifica sus huellas y sus ejecuciones de promoción. |
| `claves_dimensionales.sql` | Unicidad y obligatoriedad de `DIM_FECHA` y `DIM_CONTEXTO_SINTETICO`. Las claves de los hechos se comprueban contra sus dimensiones, con roles UTC de emisión y evento. La validación comprueba el grano de hechos y el mismo grano en la OBT. |
| `formato_ids_protegidos.sql` | La validación de origen comprueba el UUID sintético autorizado y los IDs SHA-256 deterministas, sin equivalencias con identificadores municipales. |
| `precision_decimal.sql`, `conservacion_valores.sql` | Contrato físico Snowflake, centavos enteros y escala decimal exacta. El exportador confronta Gold con la fuente y la relectura independiente contrasta Raw, Bronze, Silver y Gold por huella tipada. La OBT se compara por clave y los 20 campos. |
| `observaciones_calidad.sql`, `codigos_documentales_observados.sql` | Validación de nulos permitidos, categorías sintéticas, rangos, procedencia y signos. Los catálogos documentales del origen histórico quedan fuera del contrato sintético. |
| `resumen_y_hecho_reconciliados.sql` | Spark calcula saldo, pago neto, maduración y conteo desde el detalle Gold. La lista de claves y esos campos se contrasta con la referencia de aceptación tras la relectura Snowflake. |

Los controles distribuidos entre validación de fuente, dbt, Spark y relectura aportan evidencias diferentes. Para considerar aprobada la carga hacen falta `dbt build`, las cuatro etapas de Kestra, las reconciliaciones posteriores y la repetición independiente.
