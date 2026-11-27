# Fase 4.7A · Ensayo aislado de reentrenamiento por desempeño

El [protocolo aprobado](protocolo_fase_4_7a.md) se aplicó con la semilla `8365233266640576495` y el SHA-256 `c3f67bdeb8a870fe61394fdd42e2ef8472a24fdaf20504b4c6cbb4f8e8e2d519`. La población se generó una vez con el código congelado en `50ef93ba082bd9126a994630cf3269f65ab3761d`. Los identificadores se cotejaron contra la OBT local, la reserva anterior y la simulación ya aprobada.

| Lote | Obligaciones | Movimientos | Corte maduro UTC |
|---|---:|---:|---|
| 2031-v01 | 800 | 875 | 5 may 2031 |
| 2031-v02 | 800 | 906 | 2 jun 2031 |
| 2031-e01 | 650 | 749 | 8 dic 2031 |

[Manifiesto y huellas por lote](evidencia/fase_4_7a/manifiesto.json). Emisión y custodia se montan en servicios separados. Los dos cortes adelantados consultados desde el worker en Docker devolvieron HTTP 409. [Respuesta de custodia](evidencia/fase_4_7a/custodia-cortes.json).

## Alcance de Snowflake

El usuario de servicio tiene un único rol asignado. Sus once grants directos se limitan a la base, el esquema, el warehouse y las tablas del ensayo. La auditoría del grafo de roles y la lista de bases visibles no mostraron permisos efectivos de escritura sobre las bases históricas. `PUBLIC` hereda `SNOWFLAKE_LEARNING_ROLE`, con `CREATE SCHEMA` en `SNOWFLAKE_LEARNING_DB` y `OPERATE` en `SNOWFLAKE_LEARNING_WH`. Los permisos generales se conservaron. [Consultas y Query IDs](evidencia/fase_4_7a/permisos.json).

La aplicación verifica la cuenta, el usuario, el rol, la base, el esquema, el warehouse y el marcador del protocolo. Califica todos los destinos de escritura con `PSET4_DESEMPENO_47A.ENSAYO` y acepta exclusivamente las tablas previstas. Las pruebas de rechazo usaron un cursor simulado y verificaron que no se emitió SQL hacia destinos indebidos. [Código del ledger](../fase47a/ledger.py) · [Siete pruebas](evidencia/fase_4_7a/pytest.xml).

## Ejecución

El primer arranque aislado verificó cinco servicios saludables y copió el artefacto de v1. La consola CP1252 interrumpió la finalización de la réplica, que quedó en RUNNING. Dos preflights posteriores registraron 4,47 y 4,63 GiB en Windows frente al mínimo de 5 GiB. La continuación reutilizó la misma corrida, verificó el artefacto descargado y registró v1 de forma aislada. Se corrigió el HTTP 401 de Kestra con una contraseña local que cumple su política. La plataforma original siguió activa durante esta continuación. [Réplica recuperada](evidencia/fase_4_7a/mlflow-recuperacion-replica.json) · [Preflight de continuación](evidencia/fase_4_7a/preflight-antes-arranque.json).

## Monitoreo y alerta automática

Los dos lotes terminaron en SUCCESS. El límite superior del IC95 % fue inferior al piso de CV de 0,565943 y la brecha de costo fue al menos 0,05 en ambos lotes, al mismo cupo semanal de 10 %. PSI y las pruebas de distribución señalaron cambios en log-área, log-importe y las dos componentes del mes. La racha evaluó AUC y costo.

| Lote | ROC-AUC | IC95 % | Costo v1 | Costo regla | Brecha | Racha |
|---|---:|---:|---:|---:|---:|---:|
| 2031-v01 | 0,4308 | [0,3894, 0,4717] | 1,1650 | 1,0950 | +0,0700 | 1 |
| 2031-v02 | 0,4121 | [0,3721, 0,4503] | 1,1775 | 1,0575 | +0,1200 | 2 |

[Medición v01](evidencia/fase_4_7a/medicion-2031-v01.json) · [Medición v02](evidencia/fase_4_7a/medicion-2031-v02.json) · [Salida del flujo disparador](evidencia/fase_4_7a/salidas-flujo-2031-v02.json).

Kestra creó automáticamente `6YntLRGUA8o9rGaTZK5vWF` por `perdida_confirmada`, desde `2qGKqITybpKrvcZeVzRlwC` y con la huella de la alerta persistida. La ejecución falló al preparar las entradas, antes de iniciar tareas. La revisión 2 del flujo lee los datos directamente del trigger. El reinicio con esa revisión creó `7UAz2XzIigL2QbkD0jtWnR`, conservando el vínculo con la ejecución originada por la alerta. Un replay posterior, enviado mientras la API de reinicio todavía devolvía el estado del intento anterior, quedó en cola y se canceló antes de que ejecutara tareas. [Disparo original](evidencia/fase_4_7a/kestra-disparo-intento1.json) · [Revisión aplicada](evidencia/fase_4_7a/kestra-flujo-reentrenamiento-rev2.json) · [Replay cancelado](evidencia/fase_4_7a/kestra-replay-descartado.json).

## Ajuste, comparación y pausa

Se ajustó una sola corrida con 1.600 etiquetas maduras y los hiperparámetros de v1. MLflow aislado registró `d3b0c0a4f4a34150b68bc32101a09018` como challenger v2. La comparación usó 650 obligaciones independientes, distribuidas en 13 semanas, con scores sellados antes de liberar etiquetas.

| Indicador | Champion v1 | Challenger v2 | Regla académica |
|---|---:|---:|---:|
| Costo por obligación, cupo 10 % | 1,3138 | 1,1785 | 1,2462 |
| ROC-AUC | 0,4288 | 0,7014 | |
| Brier | 0,2794 | 0,3190 | |
| Verdaderos positivos en 65 contactos | 24 | 46 | |

El costo del challenger disminuyó 10,3 % frente al champion y 5,4 % frente a la regla. El delta pareado de costo fue −0,1354, con IC95 % [−0,1723, −0,0985]. El IC95 % del delta ROC-AUC fue [0,2186, 0,3375]. Cumplió los cuatro criterios de elegibilidad y su Brier empeoró. La ejecución llegó a **PAUSED** en `aprobacion_humana`, con ambas tareas anteriores en SUCCESS. [Ajuste y linaje](evidencia/fase_4_7a/reentrenamiento-ajustar.json) · [Comparación](evidencia/fase_4_7a/reentrenamiento-comparar.json) · [MLflow](evidencia/fase_4_7a/mlflow-ajuste.json) · [Pausa](evidencia/fase_4_7a/kestra-pausa-humana.json).

La relectura previa a la decisión verificó dos monitoreos, trece alertas, un único disparo, cuatro eventos y cero duplicados. El reintento de v01 conservó el ID original y la huella del monitoreo. Los diez servicios originales permanecieron saludables con los mismos contenedores, volúmenes y huellas de las cinco exportaciones. El registro original conserva `champion=v1` y `challenger=v3`. [Relectura y Query IDs](evidencia/fase_4_7a/relectura-snowflake.json) · [Idempotencia](evidencia/fase_4_7a/idempotencia.json) · [Preservación](evidencia/fase_4_7a/preservacion.json).

**Capturas.** La vista de Kestra del intento automático, la salida de v02 con la alerta, la vista de la ejecución corregida en PAUSED, las métricas de comparación y la corrida del challenger en MLflow aislado.

## Continuación supervisada y promoción

La aprobación humana terminó en SUCCESS. La protección temporal del worker devolvió HTTP 409 al recibir una decisión positiva. La recuperación verificó la aprobación directamente en las salidas de Kestra y su correspondencia con el ajuste, la comparación y el candidato persistidos. Snowflake registró primero la autorización y después la decisión con la huella de la pausa, el motivo y la hora de reanudación. Kestra no entregó la identidad del aprobador, por lo que quedó como `null`. [Aprobación original](evidencia/fase_4_7a/aprobacion-humana-real.json) · [Relectura de la decisión](evidencia/fase_4_7a/snowflake-promocion.json).

Se reinició únicamente el worker aislado para cargar la corrección. Kestra reintentó solo `registrar_decision` y la ejecución `7UAz2XzIigL2QbkD0jtWnR` terminó en SUCCESS. Las tres tareas previas conservaron sus recibos y MLflow conserva una única corrida de ajuste. El alias `champion` aislado pasó de v1 a v2, asociado a `d3b0c0a4f4a34150b68bc32101a09018`. El registro original mantiene `champion=v1` y `challenger=v3` y sus diez servicios están saludables. [Kestra final](evidencia/fase_4_7a/kestra-decision-final.json) · [Estado de ambos registros](evidencia/fase_4_7a/preservacion-promocion.json).

El mismo contenedor FastAPI aislado respondió con champion v1 antes del cambio y con champion v2 después. El ID de contenedor, el ID de imagen y la hora de inicio coincidieron. Una llamada a `POST /predecir` devolvió probabilidad 0,296839 con v2. La persistencia de esta API de comprobación y las operaciones municipales están deshabilitadas. [API antes](evidencia/fase_4_7a/api-antes-promocion.json) · [API después](evidencia/fase_4_7a/api-despues-promocion.json).

Las capturas 69 y 70 del usuario se incorporaron sin cambios. En las carpetas compartidas se localizaron esas dos capturas. El anexo A27 usa una captura nueva de la respuesta real de `GET /modelo`, identificada como verificación de la API. [Capturas](evidencia/fase_4_7a/capturas/) · [Exportaciones aisladas](exportaciones/fase_4_7a/) · [Guion de 6:55](demo_7_minutos.md).
