# PSet #4 · Fase 2.5 · cierre de hallazgos del PSet #2

La fase corrigió la recuperación de verificaciones pendientes, recuperó los comprobantes originales que faltaban y consolidó el diagnóstico de la población. Las seis publicaciones de Snowflake conservaron conteos, huellas y linaje. La OBT de 12.000 claves en 20 columnas sigue siendo la entrada verificada para el modelado posterior.

## Recuperación de una publicación confirmada

El inventario anterior interpretaba `OBT_AT` como trabajo terminado. Si Kestra publicaba y fallaba en la relectura, el año quedaba fuera de la lista para una nueva carga y la verificación podía perderse. La nueva lógica usa dos estados. La publicación se confirma por el ledger. La verificación se confirma mediante un recibo atómico en el volumen existente `/gold/estado-verificacion`, ligado a la identidad, conteos, huellas y linaje de la publicación. Se escribe solo después de guardar el resultado y los Query IDs de la relectura.

- `pendientes_publicacion` contiene ventanas aún sin OBT confirmada. `pendientes_verificacion` contiene ventanas publicadas sin un recibo válido para la identidad actual.
- El modo `reconciliar` recorre las cohortes indicadas, omite las cuatro tareas que preceden a la verificación y usa solo lecturas. Una ventana sin publicación se informa como `SIN_PUBLICACION`. Una ya verificada devuelve `YA_VERIFICADA`. Una pendiente se relee y devuelve `VERIFICADA` tras el cotejo.
- El recibo local es recuperable. Si se pierde, se daña o queda desfasado, un nuevo cotejo vuelve a comprobar la publicación. El ledger continúa siendo la fuente del linaje y el diseño encaja en su esquema existente.

La suite aislada insertó una publicación de prueba en SQLite, cerró toda escritura, simuló un fallo de relectura y comprobó que la ventana seguía publicada y pendiente de verificar. La recuperación escribió el recibo local y una segunda pasada lo reconoció. El contenido y el linaje de la publicación de prueba quedaron iguales. La traza SQL no registró inserciones ni modificaciones durante la recuperación. Se probaron además recibos desfasados o corruptos, cambios de linaje y la prohibición de publicar desde `reconciliar` incluso con el gate habilitado. El primer ensayo del arnés usó una conexión SQLite donde el código esperaba un cursor y dio cuatro errores. Corregido el arnés, pasaron **23 pruebas**, incluidas cuatro de recuperación. [Primer ensayo](evidencia/fase_2_5/pruebas-linux-aisladas.log) · [Ensayo corregido](evidencia/fase_2_5/pruebas-linux-corregidas.log).

En integración real se validó el YAML de Kestra sin desplegar una revisión y se ejecutó en memoria el código nuevo de inventario contra el ledger de Snowflake, con el gate cerrado. La lectura encontró **seis publicadas, cero pendientes de publicar y seis pendientes del recibo nuevo**. Las seis ya se habían verificado en la Fase 2.4. La marca queda pendiente porque esos comprobantes son anteriores al mecanismo nuevo. El cotejo de identidades confirmó que sus conteos, huellas, Execution IDs y timestamps coinciden con la relectura anterior. El modo nuevo se probó en aislamiento. La reconciliación completa desde Kestra contra Snowflake queda para la siguiente reproducción autorizada. [Validación YAML](evidencia/fase_2_5/validacion-kestra.json) · [Inventario y Query IDs](evidencia/fase_2_5/inventario-snowflake-lectura.json).

## Evidencias autónomas

Se recuperaron **25 respuestas HTTP históricas** desde el endpoint de cada task run y **15 Parquet originales** de los volúmenes, diez de Gold y cinco de Spark. Los bytes de intercambio coincidieron con las huellas de los recibos. El índice contiene 60 correlaciones por ejecución, iteración, cohorte y Query IDs cuando la operación los produce. Las lecturas independientes se identifican aparte de las ejecuciones de carga. [Índice](evidencia/fase_2_5/recuperados/indice.json).

| Clase | Archivos |
|---|---:|
| Comprobantes históricos de las Fases 2.2, 2.3 y 2.4 | 250 |
| Originales históricos recuperados en esta fase | 40 |
| Índice y resultados de comprobaciones posteriores | 11 |
| **Total cubierto por el manifiesto** | **301** |

El manifiesto registra la fecha real de consolidación, **26 de noviembre de 2026 a las 19:06:45 en Ecuador**. El ZIP público contiene 301 copias con su propio manifiesto, 290 idénticas y 11 sanitizadas. Se retiraron IP privadas y rutas locales identificadas, y se repararon los caracteres de sustitución en el YAML programado y su copia JSON. Los originales permanecieron intactos. La inspección de las copias de texto no detectó valores de credenciales bajo los patrones comprobados. [Manifiesto original](evidencia/fase_2_5/manifiesto.json) · [ZIP público](evidencia/fase_2_5/paquete-publico.zip).

Las dos variantes de comprobación usan SHA-256 y tamaños, y validan la lista de miembros del ZIP. Se comprobó la integridad con las invocaciones a servicios bloqueadas en la prueba. Una modificación probada en memoria fue rechazada por huella divergente.

```sh
python3 -B -m infra.evidencias verificar
python3 -B -m infra.evidencias verificar-zip docs/evidencia/fase_2_5/paquete-publico.zip
```

## Calidad, esquema estrella y portabilidad

El diagnóstico concilió 12.000 obligaciones y 18.988 movimientos por capa. Confirmó cero duplicados, huérfanos, nulos obligatorios, pérdidas de precisión o diferencias de OBT por clave. Los 66.159.952 centavos de obligación igualan la suma del pago al día 90 y del saldo. Se preservaron **6.865** etiquetas de clase 1, **5.135** de clase 0, las 2.000 claves de hold-out y los tres folds históricos. [Diagnóstico, controles por capa y cobertura](calidad_fase_2_5.md).

Sobre CTE de constantes en Snowflake, dos de las 15 comprobaciones iniciales expusieron falsos negativos de `calidad_y_grano` para clasificación y tipo de evento nulos. Se hizo explícita la detección y las **15 comprobaciones** coincidieron al repetir. Ambos resultados originales y sus Query IDs se conservan. Las pruebas usan las expresiones de dbt con referencias sustituidas por CTE de lectura. Los cinco builds sobre la población acumulada quedaron acreditados en la Fase 2.4. [CTE iniciales](evidencia/fase_2_5/negativos-snowflake-original.json) · [CTE corregidas](evidencia/fase_2_5/negativos-snowflake-corregido.json).

La descripción actual de dbt y la arquitectura distinguen la PK declarada de RAW `(LOTE_ID, OBLIGACION_ID, MOVIMIENTO_ID)`, la clave lógica de Gold `(LOTE_ID, MOVIMIENTO_ID)` y la relación `(LOTE_ID, OBLIGACION_ID)`. Los datos confirmaron 18.988 claves distintas bajo ambas combinaciones de movimiento. Se preservaron los manifests históricos. El diccionario se mantiene sintético y los códigos municipales quedan fuera del contrato.

La operación portable usa Python y Docker Compose con secretos externos. Incluye validación e importación de flujo, ejecución y seguimiento, inventario, iteraciones y salidas históricas. La guía usa un entorno Python del proyecto o una imagen de prueba. Se validó Compose, se comprobó el YAML sin desplegarlo, se recuperaron iteraciones históricas y se construyó una imagen Bridge separada. Su prueba HTTP, sin red externa, secretos ni volúmenes existentes, verificó las rutas y rechazó `reconciliar` en los tres endpoints de escritura. La prueba se hizo en el motor Linux disponible. [Guía portable](operacion.md#protocolo-de-reproducción-limpia-en-linux) · [Build aislado](evidencia/fase_2_5/build-bridge-aislado.log) · [Prueba HTTP](evidencia/fase_2_5/bridge-http-aislado.json) · [Iteraciones recuperadas](evidencia/fase_2_5/iteraciones-operador-portatil.json).

## Matriz de observaciones del profesor

| Observación | Estado | Corrección y evidencia | Límite restante |
|---|---|---|---|
| Kestra · trigger, retries y backfill real | **CUMPLIDO** | La Fase 2.4 acreditó trigger, retry de tarea y backfill. Esta fase verificó la detección separada de publicación y verificación, incluyendo fallo y recuperación aislados. [Pruebas](evidencia/fase_2_5/pruebas-linux-corregidas.log). | Probar una recuperación integral con el modo nuevo desplegado. El retry de escrituras por SQLSTATE `40001` sigue como política del worker. |
| Calidad · muestra inicial insuficiente | **CUMPLIDO** | Perfil cuantitativo de la población, decisiones por capa y 15 CTE comprobadas. [Diagnóstico](calidad_fase_2_5.md). | Las siete pruebas dbt genéricas cuentan con resultados positivos históricos. Sus negativos no se ejecutaron por separado en Snowflake. |
| dbt · probar mayor volumen | **CUMPLIDO** | Los cinco builds históricos culminaron sobre las seis cohortes. Se revisó la cobertura de las nueve pruebas y las CTE validaron las expresiones corregidas. [Build histórico](evidencia/fase_2_4/artefactos-2024/bridge/dbt/run_results.json). | El build integral con el SQL corregido se reserva para una reproducción autorizada. |
| Estrella · diagrama y códigos | **CUMPLIDO** | Grano, claves, cardinalidades, contextos y fechas explicitados y cotejados contra los datos. [Arquitectura](arquitectura.md). | El significado municipal de `F`, `A`, `AB` y `FA` queda fuera del dominio sintético. |
| Spark y OBT · volumen y transferencias | **CUMPLIDO** | Transferencia Gold → Spark demostrada, Parquet originales recuperados y huella OBT revalidada. [Índice](evidencia/fase_2_5/recuperados/indice.json). | La entrega gráfica se prepara a partir de ejecuciones y consultas ya comprobadas. |
| Infraestructura · reducir dependencias y reproducir | **PARCIAL** | Herramientas portátiles, imagen Linux comprobada en aislamiento, configuración funcional y protocolo desde cero. [Operación](operacion.md). | Reproducción con escritura en otro host y un destino nuevo expresamente autorizado. |
| Documento técnico · diagrama, frecuencia y evidencia | **PARCIAL** | README, arquitectura, operación, diagnóstico y paquete verificado sin servicios. [Paquete](evidencia/fase_2_5/paquete-publico.zip). | Capturas auténticas de interfaz, video y documento académico final. |

## Archivos y veredicto

- Recuperación y flujo en `ingesta/verificar_snowflake.py`, `infra/runner.py`, `kestra/ingesta.yml` y `tests/test_recuperacion.py`.
- Herramientas portátiles en `infra/compose_local.py`, `infra/operar.py`, `infra/evidencias.py` e `infra/pruebas_sql.py`.
- Calidad y clave lógica en `dbt/tests/calidad_y_grano.sql`, `dbt/models/schema.yml`, `tests/diagnosticar_calidad.py` y `docs/calidad_fase_2_5.md`.
- Documentación de entrada, contrato, arquitectura, operación y cambios en `README.md` y `docs/`. Evidencias nuevas en [fase_2_5](evidencia/fase_2_5/).

La OBT aprobada conserva el contrato y las particiones temporales requeridas. Puede alimentar las correcciones del PSet #3 una vez autorizada esa fase. Las pruebas nuevas se limitaron a aislamiento e integración de lectura. El despliegue de la recuperación, la reproducción limpia y los entregables académicos finales conservan sus propios criterios pendientes.

## Verificación de cierre en la Fase 4.5

Un proyecto Compose aislado desplegó `ingesta.yml` y reconcilió las seis cohortes en Snowflake. La repetición de 2019 reaprovechó el recibo. `dbt build` ejecutó ocho vistas y nueve pruebas exclusivamente en `PSET4_VALIDACION_AISLADA`. Spark devolvió las 2.000 filas y 20 columnas de 2019 con huella histórica idéntica. La relectura comprobó que el ledger y los objetos originales se conservaron. [Informe de integración](fase_4_5.md).
