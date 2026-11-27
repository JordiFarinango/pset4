# Fase 4.4 · Reentrenamiento y aprobación humana

## Escenario y regla previa

Se conservaron los ocho lotes de 2027, las 21 alertas y la política de la Fase 4.3. Snowflake confirmó ese inventario y cero disparadores previos de reentrenamiento. La Fase 4.4 escribe en `PSET4_SINTETICO.REENTRENO_ACADEMICO`. El usuario de servicio tiene SELECT e INSERT en los eventos y lotes nuevos, y SELECT y UPDATE en su control de concurrencia. [SQL](../snowflake/fase_4_4_aprovisionar.sql) · [Permisos verificados](evidencia/fase_4_4/permisos.json).

Antes de generar se congelaron la semilla **81475139**, los cortes, los tamaños, el calendario y el criterio de promoción. En ambos años, el generador eleva la media logarítmica de área de 5,00 a 5,55 y el tiempo de llegadas de oportunidades de pago de 58 a 92 días. Los cambios persisten durante el período. Se eligieron 400 obligaciones por lote ordenando claves, sin consultar el target para el muestreo. Las claves son disjuntas de entrenamiento histórico, evaluación anterior y producción 2027. [Plan](../config/reentrenamiento_fase_4_4.json) · [Manifiesto](evidencia/fase_4_4/manifiesto.json).

La ventana de ajuste usa los cuatro trimestres de 2028 y 1.600 etiquetas maduras al corte virtual 2029-04-02. Un año cubre variación estacional dentro del régimen persistente. La validación usa 400 obligaciones del lote `2029-t2`, cuyo corte maduro es 2029-10-02. El ajuste excluye sus claves y etiquetas. Los dos modelos puntuaron la emisión reservada y se selló la huella antes de descifrar las etiquetas. El horizonte es de 90 días y la disponibilidad individual comienza en emisión + 91 días.

El disparador por desempeño conserva la regla aprobada. Exige dos lotes maduros consecutivos con extremo superior del IC95 % de AUC por debajo de media CV − 2 DE y costo al 10 % al menos 0,05 superior a la regla. La deriva de datos sola no abre el ajuste. El calendario contempla revisión mensual y una demostración acotada. El ajuste clona el pipeline de logística del champion y conserva sus hiperparámetros.

Para habilitar una promoción se exigen al menos ocho semanas, reducción de costo de 0,05 por obligación, extremo superior del IC95 % de costo nuevo menos champion inferior a cero y extremo inferior del IC95 % de diferencia de AUC dentro de `max(0,02, 2 × DE histórica)` de no inferioridad. Se usan 1.600 réplicas pareadas de bloques circulares de cuatro semanas. La decisión humana queda en Kestra. [Flujo](../kestra/reentrenamiento.yml) · [Pausa y aprobación de Kestra](https://kestra.io/docs/use-cases/approval-processes).

## Ejecución y evaluación

La vía por desempeño terminó en `SUCCESS` en la ejecución `5QJugsUb8PQK8Q80TItfq8`, sin tarea de ajuste ejecutada. Los cuatro lotes de 2028 activaron señal de log-área y calendario. El caso más cercano fue 2028-t2, con brecha de costo +0,06 y extremo superior de AUC 0,570766, por encima del piso 0,565943. Ningún lote confirmó simultáneamente pérdida de AUC y costo. [Disparador de desempeño](evidencia/fase_4_4/desempeno-disparador.json) · [Recibo Snowflake](evidencia/fase_4_4/snowflake-desempeno.json).

El scheduler real lanzó la única ejecución de demostración el **27 de noviembre a las 02:19 de Guayaquil** (07:19 UTC). El corte de ajuste fue virtual. Kestra reutilizó el escenario persistido, entrenó una vez con 1.600 filas y llegó a `PAUSED` en la tarea `aprobacion_humana`. Se restauró la definición con los triggers deshabilitados. [Calendario](evidencia/fase_4_4/calendario-real.json) · [Ejecución pausada](evidencia/fase_4_4/kestra-calendario.json) · [Flujo restaurado](evidencia/fase_4_4/flujo-restaurado.json).

MLflow registró el run `de3aa0da2346495e8c6f39d942dab12d` con `fase=reentrenamiento`, motivo `calendario`, Git SHA `5c7e07aaa0abdaa3c8c48ba45470eebe6953b1f3`, métricas, firmas y huellas. Se conservan logística v1, SVC v2 y logística reajustada v3. El alias `challenger` apunta a v3 y `champion` sigue en v1. [Recibo de ajuste](evidencia/fase_4_4/calendario-ajustar.json) · [Comparación](evidencia/fase_4_4/calendario-comparar.json).

| Sobre las mismas 400 obligaciones de `2029-t2` | Champion v1 | Challenger v3 |
|---|---:|---:|
| ROC-AUC | 0,528305 | 0,490775 |
| Average Precision | 0,712345 | 0,687620 |
| Brier | 0,237701 | 0,222950 |
| Costo al cupo semanal del 10 % | 1,885 | 1,905 |
| Contactos | 33 | 33 |
| Verdaderos positivos | 23 | 21 |
| FP / FN | 10 / 248 | 12 / 250 |

La regla académica tuvo costo 1,905. En 13 semanas, la diferencia de costo v3 menos v1 fue **+0,020** por obligación, con IC95 % [−0,0611, +0,0990]. La diferencia de AUC tuvo IC95 % [−0,0818, +0,0031], cuyo límite inferior incumple el margen de −0,02. El challenger registró un Brier menor y **no cumple el criterio de promoción**. La decisión humana se registró como rechazo en la recuperación descrita abajo. FastAPI conserva v1. [Recibo de comparación](evidencia/fase_4_4/calendario-comparar.json) · [Relectura de eventos y lotes](evidencia/fase_4_4/snowflake-calendario.json).

## Exportaciones, tablero y controles

Los CSV acumulados preservan los valores anteriores. Sus versiones originales se archivaron con las huellas congeladas. Las exportaciones añaden los cuatro lotes de vigilancia y el hold-out etiquetado a predicciones. Monitoreo y alertas añaden las señales de los cuatro lotes de vigilancia. El tablero consulta el esquema nuevo y presenta la comparación y el estado real desde Snowflake. El reintento lógico por calendario reaprovechó el evento de escenario de la ejecución por desempeño. Quedó una sola corrida nueva y una única versión nueva. Los acumulados contienen 2.384 predicciones, 12 filas de monitoreo, 34 alertas y 412 corridas. Pasaron cuatro pruebas y los diez servicios quedaron saludables, con 5,53 GiB libres al cierre. [Verificación](evidencia/fase_4_4/verificacion-exports.json) · [Interfaz probada](evidencia/fase_4_4/tablero.json) · [Pytest](evidencia/fase_4_4/pytest.xml) · [Cierre](evidencia/fase_4_4/cierre.json).

[Reentrenamientos](reentrenamientos.csv) · [Corridas](corridas.csv) · [Predicciones](predicciones.csv) · [Monitoreo](monitoreo.csv) · [Alertas](alertas.csv).

## Capturas

| N.º | Captura |
|---:|---|
| 62 | Kestra · ejecución por desempeño y tareas de ajuste omitidas. |
| 63 | Kestra · disparo programado y ejecución en `PAUSED`. |
| 64 | MLflow · run de reentrenamiento, SHA, artefactos y versiones 1–3. |
| 65 | Comparación del hold-out, intervalos de costo y AUC y criterio congelado. |
| 66 | Tablero · cuatro lotes de vigilancia y comparación pendiente de aprobación. |
| 67 | Snowsight · eventos, huellas y lotes del esquema nuevo. |
| 68 | Decisión humana persistida, continuación exitosa y champion efectivo v1. |

## Cierre de la decisión humana

La pausa original de `743L6YAKnh9egIlAvjf43l` devolvió `aprobada=false`, el motivo escrito por el usuario y la hora de reanudación registrada por Kestra. La salida carecía de `resumed.by`. Por ello, la identidad se guardó como `null`. [Salida auténtica de la pausa](evidencia/fase_4_4/salida-pausa-real.json).

El intento original quedó en `FAILED` por la referencia obligatoria a `by`. La revisión 4 evidenció que una continuación sobre otra revisión tampoco expone el cuerpo anterior de `disparador` en las expresiones de la tarea. La revisión 5 recuperó la salida de la pausa original mediante su identificador, con evidencia obtenida por la API autenticada de Kestra. La continuación `6CHVqnepPCn0Coy5zzNDWm` terminó en `SUCCESS`. Solo se recuperó `registrar_decision`. Los estados, tiempos e intentos de las cuatro tareas previas coincidieron. [Evidencia de revisión 4](evidencia/fase_4_4/logs-recuperacion-revision4.json) · [Continuación](evidencia/fase_4_4/kestra-recuperacion-decision-final.json) · [Reinicio en otra revisión](https://kestra.io/blueprints/kestra-incident-fix-forward-replay).

Snowflake confirmó un evento `RECHAZADO` con el motivo original, sin cambios en los seis eventos anteriores ni en los cinco lotes nuevos. MLflow conserva las versiones v1, v2 y v3 y registró la decisión en el run existente. Los aliases siguen en `champion=1` y `challenger=3`. FastAPI respondió con v1. [Relectura Snowflake](evidencia/fase_4_4/snowflake-decision.json) · [Verificación de cierre](evidencia/fase_4_4/cierre-rechazo.json) · [CSV actualizado](reentrenamientos.csv).
