# Fase 3.5 · Evaluación independiente y Model Registry

## Resultado verificado el 26 de noviembre de 2026

**Logística es el champion técnico y SVC `svc-16` es el challenger.** El costo al 10 % fue idéntico para ambos y cayó 1,56 % frente a la regla académica. El límite ideal al mismo cupo fue 9,36 %, por debajo del objetivo. La configuración mantiene deshabilitados los efectos operativos reales. Ambas versiones del Registry reprodujeron los scores de 4.000 obligaciones y las ocho métricas registradas con diferencia máxima de scores **0,0**, sin volver a ajustar modelos. [Decisión](evidencia/fase_3_5/decision-academica.json) · [Prueba de carga](evidencia/fase_3_5/registro-y-reproduccion.json).

## Protocolo congelado

La fuente de entrenamiento sigue siendo la OBT autenticada de Snowflake, con las 9.510 obligaciones elegibles de desarrollo, las ocho variables de emisión y el linaje del Query ID original. Los 490 casos de embargo y las 2.000 obligaciones de 2024 se mantienen fuera de decisiones nuevas. Los finalistas aprobados son logística default y SVC `svc-16`. El tuning de TabPFN sigue pendiente para el cumplimiento literal del ranking del PSet #3. Las capturas 25–34 de las fases previas fueron revisadas externamente según el usuario y quedan por incorporar al paquete. [Plan](../config/evaluacion_fase_3_5.json) · [Finalistas aprobados](fase_3_4.md#finalistas-preliminares).

El conjunto independiente usa 2.000 emisiones por cohorte en 2025 y 2026. Las 4.000 obligaciones permiten comparar dos años y unas 104 semanas sin alterar el tamaño histórico de cohorte. La semilla es 871450329, independiente de 20261117. El generador `mc-eventos-v1` conserva implementaciones y supuestos. Su índice ordinal de cohorte empieza en el primer año de cada lote, tal como está implementado. La observación llega a 2027-12-31 para cubrir las trayectorias simuladas y la disponibilidad al día 91. Los años 2027, 2028 y 2029 se reservan respectivamente para futura simulación de producción, deriva y reentrenamiento. La reserva actual tiene origen sintético local y linaje propio. No se escriben filas en Snowflake.

Los modelos se ajustan y se congelan primero. La etapa de reserva conserva características de emisión en un Parquet y etiqueta y maduración en otro Parquet cifrado AES-GCM, con clave privada de custodia fuera de los artefactos y de Git. La puntuación ciega lee la emisión y los modelos sellados. La revelación exige un manifiesto y una huella válidos de predicciones y registra la apertura antes de descifrar. Después de esa apertura el ejecutor impide ajustar, regenerar o puntuar de nuevo. Una recuperación técnica solo puede usar los mismos archivos sellados. Es independencia metodológica dentro de una simulación local con control de acceso por etapas. No hay custodio externo ni validación municipal.

Para SVC, la sigmoide se ajusta con márgenes OOF de subventanas trimestrales expansivas dentro del train de cada fold externo. Se exige maduración anterior al corte y separación estricta de claves. El ajuste definitivo usa el train elegible completo y la sigmoide obtenida en sus subventanas internas. Logística conserva su probabilidad nativa y se evalúa su calibración. El umbral de clasificación de cada finalista maximiza balanced accuracy en OOF de desarrollo con una grilla fija de 0,05 a 0,95. En empate se elige el más cercano a 0,50 y luego el menor. La clasificación a umbral fijo se reporta por separado del ranking semanal con cupo.

El cupo principal es 10 % semanal, con sensibilidad al 5 % y al 20 %. El costo es `(FP + 3 × FN)/N`. Las recomendaciones se ordenan de mayor a menor score con desempate por SHA-256 de la clave. La meta es reducir 10 % el costo de la regla académica al mismo cupo. La decisión técnica usa la ROC-AUC pareada con intervalo al 95 % en 1.000 réplicas de bloques circulares consecutivos de cuatro semanas. Si el intervalo incluye cero, se prioriza menor costo al cupo principal, estabilidad de AUC entre cohortes, latencia y explicabilidad lineal. Los conjuntos completos comparten las mismas claves y se compara también con los baselines y el piso ideal.

## Calibración temporal en desarrollo

Los tres folds externos generaron 5.510 predicciones OOF. La auditoría verificó que en cada subventana las claves de ajuste y validación fueran disjuntas y que todas las etiquetas usadas para ajustar estuvieran disponibles antes de la primera emisión de validación. Para la sigmoide, las últimas etiquetas de las subventanas internas precedieron además al corte del fold externo. Los tamaños externos de ajuste/validación fueron 3.513/2.000, 5.487/2.000 y 7.514/1.510 para 2021, 2022 y 2023. Las sigmoides externas usaron respectivamente 1.513, 3.487 y 5.514 márgenes internos. [Subventanas y fechas](evidencia/fase_3_5/calibracion/temporal.json).

| Modelo en desarrollo | ROC-AUC | Average Precision | Brier | Log loss | Costo al 10 % | Reducción frente a la regla |
|---|---:|---:|---:|---:|---:|---:|
| Logística nativa | 0,569561 | 0,627248 | 0,242388 | 0,677684 | 1,558984 | 1,01 % |
| SVC sigmoide | 0,566129 | 0,621722 | 0,243052 | 0,679095 | 1,560436 | 0,92 % |
| SVC margen | 0,565176 | 0,620918 | — | — | 1,560436 | 0,92 % |

Los umbrales OOF congelados fueron **0,54 para ambos finalistas**. La sigmoide conservó el orden del SVC dentro de cada fold y mantuvo el costo del margen al 10 %. En el agregado OOF, logística presentó Brier y log loss menores por un margen pequeño. La mayor brecha absoluta por decil fue 0,0345 en logística y 0,0474 en SVC. Ambas curvas muestran desviaciones de calibración. [Métricas por fold](evidencia/fase_3_5/calibracion/metricas.csv) · [ROC, PR y curvas de calibración](evidencia/fase_3_5/calibracion/roc-pr-calibracion.png) · [Utilidad OOF](evidencia/fase_3_5/calibracion/utilidad.csv) · [Método de calibración](https://scikit-learn.org/1.7/modules/calibration.html).

## Evaluación independiente y selección

La evaluación cerró una sola vez sobre las mismas **4.000 claves**, con 2.290 positivas (57,25 %). El lote `89ab52fb-137b-5df3-9c80-d2b6594e7afa` contiene 2.000 obligaciones por año y 6.609 movimientos sintéticos generados. Hubo cero claves coincidentes con el historial. La secuencia está registrada con precisión de microsegundos. [Manifiesto de reserva](evidencia/fase_3_5/manifiesto-reserva.json) · [Predicciones selladas por clave](evidencia/fase_3_5/predicciones-selladas.parquet) · [Evaluación por clave](evidencia/fase_3_5/evaluacion/evaluacion-por-clave.parquet).

| Paso observado el 26 de noviembre de 2026 | Hora de Guayaquil | Recibo |
|---|---|---|
| Congelación de los dos pipelines y umbrales | 22:27:25 | [Huella de modelos](evidencia/fase_3_5/modelos-congelados.json) |
| Separación y cifrado de etiquetas | 22:28:00 | [Manifiesto](evidencia/fase_3_5/manifiesto-reserva.json) |
| Prueba de acceso anticipado bloqueada antes de descifrar | 22:28:07 | [Prueba negativa](evidencia/fase_3_5/prueba-bloqueo-antes-del-sello.json) |
| Sellado de ambos scores y de las referencias | 22:28:25 | [Sello](evidencia/fase_3_5/sello-predicciones.json) |
| Revelación única de las etiquetas y evaluación | 22:28:54 | [Revelación](evidencia/fase_3_5/revelacion.json) · [Decisión](evidencia/fase_3_5/decision-academica.json) |

El plan conservó la huella `6ff6451b3b23d76ee4fc66f77bd73db3b68f06db6170e79b8446e2e47a85b9c3`. El Parquet de predicciones selladas tiene SHA-256 `5fbbcb681914fee694ee18c346f5d580147492016c812f88ee50442165104ca3`. Los recibos contienen además las huellas de emisión, claves, etiquetas cifradas, configuración y código del generador. La prueba posterior confirmó que el ejecutor bloquea un nuevo ajuste tras la revelación.

| Modelo | ROC-AUC | Average Precision | Precision | Recall | F1 | Balanced accuracy | Brier | Log loss |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Logística | 0,578087 | 0,630882 | 0,615686 | 0,685590 | 0,648760 | 0,556245 | 0,240302 | 0,673527 |
| SVC sigmoide | 0,576051 | 0,632862 | 0,616986 | 0,647162 | 0,631714 | 0,554575 | 0,240979 | 0,674889 |

Las matrices a umbral 0,54, en orden `[[TN, FP], [FN, TP]]`, fueron `[[730,980],[720,1570]]` y `[[790,920],[808,1482]]`. Las curvas de probabilidad conservan una brecha máxima por decil de 0,0327 y 0,0507, respectivamente. El CSV incluye la regla académica, Dummy, importe y la opción sin recordatorios en las mismas claves. [Métricas](evidencia/fase_3_5/evaluacion/metricas.csv) · [Matrices](evidencia/fase_3_5/evaluacion/confusion.json) · [ROC, PR y calibración](evidencia/fase_3_5/evaluacion/roc-pr-calibracion.png).

El bootstrap pareado usó 105 semanas y obtuvo un IC 95 % de **[−0,00658, 0,01027]** para la diferencia de ROC-AUC logística menos SVC. El intervalo de diferencia de costo fue [−0,01076, 0,01009]. Como el primer intervalo incluye cero y ambos tuvieron el mismo costo al 10 %, resolvió el menor rango de ROC-AUC por cohorte **0,00445 en logística** y **0,00921 en SVC**. Así, logística quedó como `champion` técnico del prototipo y SVC como `challenger`. [Intervalos](evidencia/fase_3_5/evaluacion/intervalos.json) · [Métricas por cohorte](evidencia/fase_3_5/evaluacion/subgrupos-y-cohortes.csv).

## Utilidad académica al cupo semanal

Se seleccionan hasta `floor(N semanal × cupo)` casos en cada semana UTC por score descendente. La llave `SHA-256(lote:obligacion)` da orden reproducible en empates. El score de la regla académica y el importe declarado se comparan como políticas de ranking separadas. Los umbrales fijos sirven para medir clasificación y la matriz de confusión. Todas las políticas usan las mismas 4.000 obligaciones y `FP=1, FN=3`.

| Cupo 10 % | Contactos | FP | FN | Costo por obligación | Reducción vs. regla | Precision@K | Recall@K | Lift |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Logística | 353 | 125 | 2.062 | 1,57775 | 1,56 % | 64,59 % | 9,96 % | 1,128 |
| SVC | 353 | 125 | 2.062 | 1,57775 | 1,56 % | 64,59 % | 9,96 % | 1,128 |
| Regla académica | 353 | 150 | 2.087 | 1,60275 | 0,00 % | 57,51 % | 8,86 % | 1,004 |
| Priorización por importe | 353 | 149 | 2.086 | 1,60175 | 0,06 % | 57,79 % | 8,91 % | 1,009 |
| Dummy | 353 | 157 | 2.094 | 1,60975 | −0,44 % | 55,52 % | 8,56 % | 0,970 |
| Sin recordatorios | 0 | 0 | 2.290 | 1,71750 | −7,16 % | — | 0,00 % | — |
| Ideal con cupo | 353 | 0 | 1.937 | 1,45275 | 9,36 % | 100,00 % | 15,41 % | 1,747 |

El objetivo del 10 % al cupo principal exigía un costo de **1,442475**. El piso ideal fue **1,45275**, de modo que el objetivo era matemáticamente inalcanzable en estas 105 semanas al 10 %. El IC 95 % de reducción fue de 0,23 % a 2,81 % para logística y de 0,26 % a 2,72 % para SVC.

| Sensibilidad | Contactos con cupo | Reducción logística | Reducción SVC | Reducción máxima ideal | ¿Meta matemáticamente alcanzable? |
|---|---:|---:|---:|---:|---:|
| 5 % | 146 | 0,66 % | 0,78 % | 3,89 % | No |
| 10 % | 353 | 1,56 % | 1,56 % | 9,36 % | No |
| 20 % | 759 | 3,52 % | 2,84 % | 22,27 % | Sí |

Ningún finalista alcanzó la mejora del 10 % en los escenarios medidos. La regla académica permanece como respaldo para el diseño de inferencia. [Utilidad completa a los tres cupos](evidencia/fase_3_5/evaluacion/utilidad.csv) · [Desglose semanal](evidencia/fase_3_5/evaluacion/utilidad-semanal.csv).

## Explicabilidad y subgrupos

En logística, los coeficientes de mayor magnitud incluyen uso comercial (+0,2231), zona Z1 (+0,2075) y seno del mes (−0,2036). El log-importe estandarizado tiene coeficiente +0,1400. Estos valores actúan sobre las log-odds tras el preprocesamiento, con codificación indicadora y regularización. Para SVC, tres permutaciones sobre la validación 2023 de desarrollo midieron la pérdida de ROC-AUC sobre el margen del estimador base. El seno del mes mostró una pérdida media de 0,0660 y zona de 0,0078. Los valores pequeños o negativos tienen alcance limitado a esa prueba. Los ejemplos usan tres filas sintéticas de desarrollo y sus probabilidades. [Coeficientes](evidencia/fase_3_5/calibracion/coeficientes-logistica.csv) · [Importancia SVC](evidencia/fase_3_5/calibracion/importancia-svc.csv) · [Ejemplos logística](evidencia/fase_3_5/calibracion/ejemplos-logistica.csv) · [Ejemplos SVC](evidencia/fase_3_5/calibracion/ejemplos-svc.csv).

Al cupo principal, las tasas de asignación de logística y SVC fueron 13,37 % y 13,37 % en Z1 (`n=1.541`), frente a 2,20 % y 3,19 % en Z3 (`n=908`). Por uso, comercial (`n=782`) recibió 40,66 % y 38,49 %, frente a 1,03 % y 1,59 % en residencial (`n=2.829`). Por canal, digital (`n=1.210`) recibió 1,90 % y 2,89 %, frente a 13,16 % y 12,44 % en presencial (`n=965`). Para canal faltante (`n=74`) se reportan contactos y costos descriptivos. El protocolo exigía al menos 100 casos y 10 por clase para publicar métricas de discriminación y calibración de cada grupo. Las diferencias reflejan asociaciones del simulador y del ranking. La concentración por uso y canal requiere revisión humana en cualquier análisis ulterior y carece de interpretación causal. [Resultados completos por grupo](evidencia/fase_3_5/evaluacion/subgrupos-y-cohortes.csv).

## Ajuste definitivo, trazabilidad y recursos

Cada pipeline definitivo se ajustó sobre las mismas 9.510 filas del snapshot autenticado de `PSET4_SINTETICO.OBT.OBT_PREDIAL`, Query ID `01c8ae12-030a-1f57-0013-16ae000bb336`. El SHA de ajuste, registrado en MLflow antes de la reserva, fue `e16a664a8d737ee056d7598cbacfc6f078da5276`. La sigmoide definitiva del SVC usó 7.510 márgenes de 16 subventanas. El SVC RBF conservó `C=13,9012534`, `gamma=0,002599495`, pesos balanceados y `probability=False` en el estimador base. Los recibos incluyen versiones, parámetros efectivos, firma, ejemplo de entrada y la huella de cada archivo `skops`. [Git de entrenamiento](evidencia/fase_3_5/git.json) · [Recibo Snowflake](evidencia/fase_3_1/lectura-snowflake.json) · [Logística](evidencia/fase_3_5/ajuste-logistica.json) · [SVC](evidencia/fase_3_5/ajuste-svc.json).

| Modelo | Ajuste del pipeline final | Inferencia de 4.000 filas | Tiempo medio por fila en el lote |
|---|---:|---:|---:|
| Logística | 0,072 s | 0,035 s | 0,009 ms |
| SVC | 4,675 s | 3,152 s | 0,788 ms |

El tiempo de ajuste de la tabla mide cada pipeline sobre 9.510 filas. Incluyendo los folds, la calibración final y el registro de artefactos, el proceso supervisado de ajuste tomó unos 111 s. La reserva, puntuación, evaluación y Registry se ejecutaron uno por vez. En los pasos definitivos, el mínimo de RAM libre fue 7,68 GiB, el mayor RSS del trabajador fue 0,55 GiB y el pico observado de Kestra fue 81,84 % de su límite. Los cinco servicios iniciaron saludables en cada etapa y siguieron saludables al cierre. El supervisor no aplicó ninguna detención por recursos. [Resumen](evidencia/fase_3_5/recursos/resumen.json) · [Preflight de cierre](evidencia/fase_3_5/recursos/preflight-cierre.json).

### Incidencias y conservación de corridas

Antes de la reserva se conservaron y corrigieron tres incidencias técnicas. La permutación se ejecutó con el estimador SVC base ajustado porque el envoltorio calibrado no implementa `fit`. Los importes decimales se convirtieron a números de punto flotante para el cálculo de utilidad. Los parámetros efectivos se registraron con `MlflowClient.log_param` después de que el cliente rechazó la llamada plural. La calibración del último intento parcial quedó registrada como `FINISHED` y se conserva aparte. MLflow también emitió una advertencia de esquema de enteros. El único campo entero, `PLAZO_DIAS_SIMULADO`, es obligatorio y no admite nulos según el contrato. [Fallo de permutación](evidencia/fase_3_5/recursos/ajustar-intento-inicial/proceso.log) · [Fallo de importes](evidencia/fase_3_5/recursos/ajustar-intento-importes/proceso.log) · [Fallo de registro](evidencia/fase_3_5/intento-registro-parametros/ajustar/proceso.log) · [Ajuste definitivo](evidencia/fase_3_5/recursos/ajustar/proceso.log).

La exportación final de MLflow contiene **411 corridas únicas, 401 `FINISHED` y 10 `FAILED`**. La auditoría cotejó intactas las 403 corridas precedentes, sus estados, tags, parámetros y métricas exportadas. Las tres incidencias quedaron registradas como `FAILED` con IDs `df5ca475c73d430ca498c9a38bb1bb50`, `f457c00c655d4979935d145c8181bfc3` y `f7b7f68117c64082934e73608100e1af`. [CSV](corridas.csv) · [Preservación de historial](evidencia/fase_3_5/preservacion-fase-3-4.json) · [Cotejo final](evidencia/fase_3_5/verificacion-final.json).

## Registry local verificado

El registro `pset4-predial-urbano-modelo` contiene ambas versiones en estado `READY`. Se cargaron desde las URI del Registry y se cotejaron los scores por clave, las ocho métricas contra los runs y sus firmas y ejemplos de entrada.

| Alias | Modelo | Versión | Run ID | Claves | Máxima diferencia de score |
|---|---|---:|---|---:|---:|
| `champion` | Logística | 1 | `460a2ac4d2a84f6bae55cce0639177dc` | 4.000 | 0,0 |
| `challenger` | SVC | 2 | `ba4e7e2442d94860b6a9555effe589c5` | 4.000 | 0,0 |

El run de calibración definitivo es `9dd332ee8af747ec9bff138842da34f0` y el de evaluación es `677de8395fed4e85a53a7b9bc26a06d1`. Ambas versiones conservan el mismo SHA y la fuente de Snowflake. La carga por alias no repitió ajustes. [Recibo de Registry](evidencia/fase_3_5/registro-y-reproduccion.json) · [Servidor local MLflow](http://127.0.0.1:5004/#/models/pset4-predial-urbano-modelo).

## Reproducción y contrato de inferencia

El contrato de entrada exige las ocho claves de emisión, rechaza campos adicionales y permite nulos en log-área y canal. La salida lleva el score, su tipo, alias, versión, run ID, Git SHA, timestamp UTC y linaje de entrenamiento. El cargador usa el alias del Registry local. Ante una indisponibilidad de carga recuperable verifica la huella de la regla académica antes de usarla como respaldo. La prueba de esquema cubre una entrada y una respuesta completas, campos ajenos al contrato y un plazo fuera del catálogo. El fallo de carga se inyectó únicamente en la prueba. [Contrato preliminar](../config/contrato_inferencia_fase_3_5.json) · [Cargador](../infra/registro35.py) · [Verificación final](evidencia/fase_3_5/verificacion-final.json).

Para reproducir las métricas, cargar las dos versiones por alias, usar las ocho features de `emision-reservada.parquet`, cotejar por `LOTE_ID` y `OBLIGACION_ID` en el orden sellado y usar los umbrales del recibo. La ejecución de `registro` reproduce los scores y las métricas del run si el checkout corresponde al SHA de ajuste. El notebook 05 lee los recibos ya obtenidos y puede abrirse con las salidas guardadas. [Notebook ejecutado](../notebooks/05_seleccion.ipynb) · [Recibo de ejecución](evidencia/fase_3_5/ejecucion-notebooks.json) · [Documentación de MLflow Registry](https://mlflow.org/docs/latest/ml/model-registry/workflow/).

La referencia de negocio y la revisión humana permanecen en el diseño académico. Cualquier uso municipal requeriría datos autorizados, validación independiente, revisión de equidad y una decisión institucional. Esta fase corresponde a un prototipo sin envío de recordatorios ni decisiones sobre obligaciones reales. La experimentación literal de hiperparámetros de TabPFN sigue pendiente, conforme a la decisión aprobada en la Fase 3.4.

## Capturas auténticas requeridas

| N.º | Vista | Elementos que deben quedar visibles |
|---:|---|---|
| 35 | MLflow → experimento `pset4_predial_urbano` → filtrar `tags.fase = 'fase_3_5'` | Corridas de calibración, finalistas y evaluación. Mostrar estados `FINISHED` y `FAILED` con IDs. |
| 36 | MLflow → run de calibración → Metrics y Artifacts | SHA de ajuste, Brier y log loss de ambos modelos, carpeta `calibracion` y trazas de subventanas. |
| 37 | Notebook 05 → evaluación independiente | Secuencia de sellado y revelación, métricas y gráficos de ROC, precisión–recall y calibración. Tomar el bloque de utilidad al 10 % en una segunda toma si hace falta. |
| 38 | MLflow → Models → `pset4-predial-urbano-modelo` | Las dos versiones y sus aliases. Abrir el detalle de ambas para que se vean el run de origen, familia, Git SHA y tag de operación real. |
| 39 | MLflow → runs finalistas → Artifacts → `modelo` | `MLmodel` con firma, ejemplo de entrada y paquete `skops` de cada versión. |
| 40 | MLflow → run de evaluación → Artifacts → `registro-y-reproduccion.json` | URI de cada alias, filas reproducidas, diferencia máxima de scores y cero reajustes. |

Las capturas 25–34 de 3.2 y 3.3 se mantienen pendientes de incorporación al paquete tras revisión externa. Excluir credenciales y la clave de custodia de todas las capturas. Los recibos de esta fase proceden de ejecuciones locales auténticas. No se realizó push.
