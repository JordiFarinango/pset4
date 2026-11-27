# Fase 4.7A · Prerregistro del disparo por desempeño

Diseño propuesto antes de generar datos, ajeno al calendario de la Fase 4.4. La [configuración predeclarada](../config/protocolo_fase_4_7a.json) tiene SHA-256 `c3f67bdeb8a870fe61394fdd42e2ef8472a24fdaf20504b4c6cbb4f8e8e2d519`. Su implementación deberá registrar también el commit, la huella de la referencia de desarrollo y la de cada artefacto de origen antes de generar. Alcance de esta entrega: diagnóstico y diseño.

## Diagnóstico de las secciones 7.1, 7.2 y 7.4

- **7.1**. La política exige dos lotes maduros consecutivos con límite superior del IC95 % de ROC-AUC estrictamente inferior a `media CV − 2 DE ≈ 0,565943` **y** costo del champion menos regla de al menos `0,05` por obligación, comparados al mismo cupo de 10 % con FP=1 y FN=3. Un lote que incumple alguna condición o carece de intervalo válido rompe la racha. PSI y las demás señales de datos son diagnósticas. En 2028-t2 la brecha fue `+0,060`, pero el límite superior de AUC fue `0,570766`. La rama por desempeño pasó sin ejecutar ajuste. [Política de monitoreo](../config/monitoreo_fase_4_3.json) · [Resultado previo](fase_4_4.md#ejecución-y-evaluación).
- **7.2**. El YAML tiene un trigger de flujo que consume un booleano de monitoreo. El worker de monitoreo lee los ocho lotes fijos de 2027 y el worker de ajuste vuelve a decidir sobre el escenario histórico 2028–2029. La salida del trigger no identifica la alerta que autorizó el ajuste. La evidencia previa se obtuvo por calendario. Falta demostrar la cadena desde la alerta persistida hasta el entrenamiento en el mismo ciclo. [Monitoreo](../kestra/monitoreo.yml) · [Reentrenamiento](../kestra/reentrenamiento.yml) · [Worker](../reentrenamiento/worker.py).
- **7.4**. El ciclo anterior acreditó registro de v3, comparación, pausa y rechazo. El nuevo ensayo debe enlazar observaciones maduras, alerta real, disparo automático, una corrida, challenger, comparación y decisión humana. La promoción será condicional y se limitará al entorno aislado. Se preservan el champion v1 y el challenger v3 del entorno aprobado.

## Escenario predeclarado

Se simula una ventanilla de regularización para comercios o zona Z1, junto con mayor tiempo de espera para obligaciones de al menos USD 75 fuera de esos grupos. La ventanilla reduce la escala base de espera de 58 a 18,56 días y sube la probabilidad base de pago completo de 0,42 a 0,67. Fuera de la ventanilla, las obligaciones de mayor importe pasan a 84,10 días, con probabilidad base intacta. Se conserva el cambio documentado de media log-área a 5,55 para probar deriva de datos además del cambio en el mecanismo de pagos.

Los coeficientes históricos de logística ponderan uso comercial y Z1. La regla académica pondera importe y mes. Por ello, el cambio tiene una hipótesis contrastable de deterioro relativo. El generador aplica la intervención a movimientos y nunca recibe scores, rankings, residuos ni etiquetas. El target se deriva del saldo al cierre inclusivo del día 90 y se libera en emisión + 91. Las acciones y los importes son ficticios.

| Lote UTC | Emisiones en intervalo semiabierto | Corte maduro | Claves fijas |
|---|---|---|---:|
| 2031-v01 | 06 ene–03 feb 2031 | 05 may 2031 | 800 (200 × 4 semanas) |
| 2031-v02 | 03 feb–03 mar 2031 | 02 jun 2031 | 800 (200 × 4 semanas) |
| 2031-e01 | 09 jun–08 sep 2031 | 08 dic 2031 | 650 (50 × 13 semanas) |

La semilla única `8365233266640576495` se obtuvo del identificador del escenario por SHA-256, sin simular ni comparar semillas. Cada lote recibe un subflujo independiente. Las cuotas, ventanas y claves se fijan antes de los movimientos. En el reloj lógico se sellan scores al emitir, se libera cada lote maduro en orden y solo se ajusta al confirmarse la alerta del segundo lote. La ventana móvil fijada comprende las 1.600 observaciones recientes bajo el nuevo régimen. El hold-out empieza después del corte de ajuste, conserva claves disjuntas y custodia de etiquetas separada. Tras sellar los dos scores, se evalúa el mismo hold-out para ambos. El gate de promoción conserva los mínimos y los intervalos pareados de la Fase 4.4. Si la racha no se confirma, se conservan ambos resultados y se cierra sin ajuste, nueva semilla, cambios de parámetros ni recurso al calendario.

## Cambios requeridos para una ejecución posterior

1. Preparar un proyecto Compose y namespace de Kestra separados, con PostgreSQL, estado, backend y artefactos MLflow propios. Replicar en lectura el artefacto aprobado de v1 y verificar su SHA-256 y linaje. Usar un Registry local al ensayo, con su propio `champion` y `challenger`. Cualquier cambio de alias o prueba de recarga por la API se hará solo allí.
2. Preparar, con autorización posterior, destino y rol de escritura exclusivos para el ensayo en Snowflake. El flujo de monitoreo por lote deberá persistir métricas y alertas en ese destino y propagar una identidad verificable de alerta, escenario, lote y huella. El ajuste verificará esa identidad en el ledger y deduplicará por ciclo y alerta. Se reutilizará la misma regla de racha para alerta y disparo, sin recalcular sobre otra población. La vía calendario quedará deshabilitada en esta demostración.
3. Parametrizar ventanas, tamaños y base del worker aislado. Reutilizar el pipeline y los hiperparámetros de v1. Registrar corrida con `fase=reentrenamiento`, `motivo=desempeno`, SHA, huellas y Execution ID, y registrar el candidato como `challenger`. Mostrar ambos resultados en la pausa. Guardar el motivo humano, y tras una aprobación elegible comprobar la API aislada sin reconstruir. Si se rechaza, conservar su champion. Guardar recibos y Query IDs separados de las exportaciones previas.
4. Antes de habilitar el ensayo, probar de forma aislada casos de umbral exacto, lote inmaduro, solo deriva de datos, racha interrumpida, duplicación de alerta, solapamiento de claves y escritura fuera de destino. Cotejar huellas de los datos, métricas y evidencias anteriores y los aliases del entorno aprobado antes y después.

## Recursos

El host tenía **6,35 GiB de RAM libre** y aproximadamente **1.003 GiB de disco libre** al revisar el diseño. Es una medición del host, sin arrancar servicios. La ejecución requiere el preflight existente de 5 GiB libres, 10 GiB de disco y al menos 4 CPU y 4 GiB visibles en el motor Docker, sin presión de servicios. Para coexistir con la plataforma aprobada, se propone otro host con 8 GiB libres de partida o confirmar margen real específico antes de arrancar el proyecto aislado. Logística puede ejecutarse en CPU con un solo ajuste y sin Spark ni GPU. El costo dominante será el remuestreo, que puede procesarse por bloques conservando su estadístico y sus semillas. Se requiere un warehouse académico XS y un rol que solo pueda escribir en el destino nuevo.

No se generaron lotes, entrenaron modelos, escribieron datos en Snowflake ni desplegaron flujos. No se hizo push.
