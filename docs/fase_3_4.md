# Fase 3.4 · Tuning con validación temporal

El estudio `tuning-v1` utiliza el snapshot autenticado de `PSET4_SINTETICO.OBT.OBT_PREDIAL`, Query ID `01c8ae12-030a-1f57-0013-16ae000bb336`, las ocho variables de emisión y los folds congelados de 2021, 2022 y 2023. El cupo semanal principal permanece en 10 %, con sensibilidad de 5 % y 20 % y costo `(FP + 3 × FN) / N`. El hold-out de 2024 y la evaluación independiente permanecen reservados. [Referencias explícitas de experimentos](../config/referencias_experimentales.json) · [Manifiesto congelado](../config/tuning_fase_3_4.json).

## Elegibilidad y enunciado académico

El enunciado original del PSet #3, §7, página 4, pide ajustar los tres mejores candidatos de la etapa anterior, con al menos 30 configuraciones por modelo y el mismo esquema de validación. En el benchmark general los tres primeros fueron logística, TabPFN y SVC. La fase cubre el diseño de 90 configuraciones y 270 ajustes entre las familias convencionales elegibles logística, SVC e HistGradientBoosting. El cumplimiento literal respecto de TabPFN requiere 30 configuraciones de ese candidato o la aceptación docente de la sustitución por HistGradientBoosting.

TabPFN V2 CPU necesitó 763,45 s de inferencia para una configuración de un estimador sobre los tres folds. A igual costo, 30 configuraciones demandarían aproximadamente **6,36 h** de inferencia. Una grilla técnicamente pertinente combina `n_estimators ∈ {1, 2, 4}`, cinco valores de `OUTLIER_REMOVAL_STD ∈ {None, 3, 5, 8, 12}` y dos valores de `FEATURE_SHIFT_METHOD ∈ {shuffle, rotate}`. Los dos últimos son parámetros internos admitidos por la versión instalada. La grilla permite variar ensemble, tratamiento de extremos y permutación de las mismas ocho variables de emisión. Si el tiempo escala con el ensamble, el presupuesto se acerca a **14,85 h**. Ambas estimaciones omiten preparación, verificaciones y reintentos. La estrategia conserva todas las filas y etiquetas maduras, usa el mismo pipeline de entrada y replica cada combinación en las tres ventanas. En un laboratorio con GPU compatible se mediría primero el mayor fold con el checkpoint y los límites aprobados. Reutilizar logits OOF para probar temperaturas o corrección por prevalencia con validación temporal interna abarataría un estudio de calibración separado. Una transformación monótona del mismo score tampoco cambia su ROC-AUC. Contabilizar ese estudio en la rúbrica requiere confirmar con el docente qué considera una configuración y cómo distingue predicción de ajuste. Esta fase conserva TabPFN como referencia completa. [Evidencia TabPFN](fase_3_3.md#benchmark-completo-de-tabpfn) · [Implementación oficial](https://github.com/PriorLabs/TabPFN).

La métrica de train de TabPFN bajo el mismo contexto no es comparable con la de un convencional entrenado y luego aplicado a sus inputs de train. La atención de contexto recibiría las etiquetas de las mismas filas consultadas. Una evaluación diagnóstica por exclusión o por cortes internos puede evitar esta fuga, con un contexto distinto para cada conjunto consultado. El benchmark conserva únicamente las métricas de validación y el tiempo de preparación e inferencia observados. El panel consolidado usa scores OOF ya guardados y agrega cero ajustes de TabPFN.

## Configuraciones congeladas

| Familia | Búsqueda | Parámetros y justificación |
|---|---|---|
| Logística | Grilla exhaustiva de 30 | 15 niveles logarítmicos de `C` entre 10⁻⁴ y 10² y dos pesos `None` y `balanced`. `C` controla la regularización y los pesos exploran el desbalance moderado sin modificar la función de costo operativo. |
| SVC | Aleatoria log-uniforme reproducible con 30 combinaciones únicas | `C` entre 10⁻³ y 10² y `gamma` entre 10⁻⁴ y 1. Quince muestras para cada peso de clase cubren ambos escenarios. Un `C` bajo regulariza errores y `gamma` ajusta la localidad del kernel. El margen sirve para ROC-AUC y AP. |
| HistGradientBoosting | Grilla exhaustiva de 30 | Cinco tasas logarítmicas entre 0,01 y 0,2, {7, 15, 31} hojas y L2 {0, 1}. Limitar hojas y aumentar L2 contienen la complejidad observada en el default. Mantener la cantidad de iteraciones deja explícito el costo de tasas más bajas. |

Se validan todos los parámetros con scikit-learn 1.7.2 antes de iniciar. Para cada configuración se ajusta el mismo pipeline de emisión dentro del train del fold. Los parámetros ajenos a la búsqueda conservan defaults y las semillas de folds se mantienen en 20261117–20261119. Las ganadoras se ordenan por ROC-AUC media, luego AP media e ID estable. Los tres cortes se resumen con desviación estándar muestral. La comparación pareada contra defaults registra la ganancia y su variación. La selección dentro del conjunto de búsqueda y los folds correlacionados limitan cualquier inferencia de superioridad.

El preflight tras liberar memoria registró 7,02 GiB libres y los cinco servicios saludables. Se conservan el umbral de inicio de 5 GiB, la reserva de 3 GiB y el RSS máximo de 3 GiB. El tuning usa un worker con dos hilos, métricas y parámetros en MLflow y OOF comprimidas en Parquet. El presupuesto convencional inicial es 5–20 minutos a partir de los tiempos anteriores y el costo adicional de puntuar train, guardar y conciliar 270 ajustes. Las mediciones reales sustituyen esta proyección al cierre. La jerarquía usa una corrida de familia, una por configuración y tres por fold. Una recuperación requiere coincidencia de Git, manifiesto, versión, código, snapshot, particiones, padre, OOF y métrica de cada fold cerrado. [Preflight](evidencia/fase_3_4/preflight-inicial.json).

## Diseño de calibración temporal de SVC

Se conserva `probability=False`. Si los márgenes deben convertirse en probabilidades, dentro de cada fold externo se definirán subventanas de emisión cronológicas y expansivas en su train. Cada modelo interno usará etiquetas maduras estrictamente antes del inicio de su subventana. Se obtendrán márgenes OOF internos de la misma configuración y se ajustará una sigmoide con esos márgenes y etiquetas. Para puntuar el fold externo, se reajustará SVC con su train completo y se aplicará la sigmoide congelada. El fold externo servirá para contrastar Brier, log loss, curva de calibración, ROC-AUC, AP y costo bajo cupo. La decisión de calibrar se congela antes de la evaluación independiente. Esta fase conserva los márgenes sin calibrar y no ejecuta este diseño. [Calibración en scikit-learn 1.7](https://scikit-learn.org/1.7/modules/calibration.html) · [Documentación de SVC](https://scikit-learn.org/1.7/modules/generated/sklearn.svm.SVC.html).

## Resultados verificados el 26 de noviembre de 2026

Se cerraron **90 configuraciones y 270 ajustes reales** con los tres folds completos. Se comprobaron **495.900 predicciones por clave**, y por cada fold se recalcularon ROC-AUC y AP a partir del Parquet. Las 363 corridas nuevas terminaron en `FINISHED` y se distribuyen en 3 padres, 90 configuraciones y 270 folds. El historial total suma **403 corridas, 396 `FINISHED` y 7 `FAILED`**. Los siete fallos son de fases anteriores. No hubo configuraciones fallidas, incompletas ni advertencias capturadas en el lote actual. La auditoría cotejó también las 854 métricas, los SHA y las relaciones padre de las 40 corridas precedentes. El Model Registry sigue vacío. [Exportación de MLflow](corridas.csv) · [Verificación de jerarquía y artefactos](evidencia/fase_3_4/verificacion-final.json) · [Conservación de la Fase 3.3](evidencia/fase_3_4/conservacion-fase-3-3.json).

El experimento se ejecutó desde el árbol limpio del commit local `5080affb5c727b6017d9f8a6b94402e1191cccc0`. El manifiesto tiene SHA-256 `a65abdfc606b239b914da240687bc47851267a6a004c6fb7eb4c21470149f2db`. La comprobación de recuperación encontró el fold definitivo para una identidad exacta y rechazó una identidad distinta, sin repetir el ajuste. Los notebooks ejecutados y el cierre documental quedaron como cambios locales posteriores. El worker tomó unos **15 min 39 s**, llegó a 520,1 MiB de RSS y observó al menos 6,79 GiB libres. Kestra llegó a 81,81 % de su límite en las 28 muestras de Docker. Se conservaron activos los servicios. Los 270 Parquet comprimidos ocupan 25,08 MiB en el workspace. El pipeline, parámetros efectivos, semillas, procedencia y predicciones permiten reproducir cada configuración sin duplicar modelos en el Registry. [Git](evidencia/fase_3_4/git.json) · [Auditoría de archivos](evidencia/fase_3_4/auditoria-git.json) · [Recursos](evidencia/fase_3_4/tuning-v1/intentos/1795745063624/recursos.json) · [Manifiesto y métricas](evidencia/fase_3_4/tuning-v1/manifiesto-ejecucion.json).

### Benchmark completo y sobreajuste

| Familia | Mejor configuración | ROC-AUC default ± DE | ROC-AUC ajustada ± DE | Ganancia media pareada ± DE | AP ajustada | Brecha default → ajustada |
|---|---|---:|---:|---:|---:|---:|
| Logística | `logistica-27` · C 37,27594 · sin peso | 0,570464 ± 0,002261 | 0,570510 ± 0,002194 | +0,000046 ± 0,000067 | 0,628853 | 0,004606 → 0,004523 |
| SVC | `svc-16` · C 13,90125 · gamma 0,00259949 · balanced | 0,554149 ± 0,015608 | 0,566985 ± 0,006189 | +0,012836 ± 0,021771 | 0,623472 | 0,103139 → 0,005241 |
| HistGradientBoosting | `hist_boosting-01` · tasa 0,01 · 7 hojas · L2 0 | 0,542359 ± 0,020856 | 0,563342 ± 0,003850 | +0,020983 ± 0,019022 | 0,615840 | 0,341447 → 0,035278 |

La ganancia de logística queda por debajo de la variación entre folds y no justifica afirmar una mejora. La de SVC supera la dispersión de la versión ajustada, pero queda por debajo tanto de la dispersión del default como de la diferencia pareada. Se conserva como mejora descriptiva y con incertidumbre. En HistGradientBoosting la ganancia supera ambas desviaciones de CV y la pareada en estas ventanas. Se seleccionó la configuración entre 30 en los mismos folds y esa evidencia se limita al conjunto de desarrollo.

En SVC, `svc-12` (C 83,77 y gamma 0,4942) alcanzó AUC train 0,95011 y AUC CV 0,50891. Su brecha fue 0,44120. El ganador usó un gamma mucho menor en la grilla y redujo la brecha del default a 0,00524. En HistGradientBoosting, `hist_boosting-29` (tasa 0,2 y 31 hojas) obtuvo AUC train 0,93726 y CV 0,53241, con brecha 0,40485. El ganador combinó la tasa más baja y el menor número de hojas de la grilla. [Comparación pareada](evidencia/fase_3_4/tuning-v1/default-vs-tuning.csv) · [Ranking completo](evidencia/fase_3_4/tuning-v1/ranking-completo.csv) · [Métricas de 90 configuraciones](evidencia/fase_3_4/tuning-v1/metricas-por-configuracion.csv) · [Métricas por fold](evidencia/fase_3_4/tuning-v1/metricas-por-fold.csv) · [Estados](evidencia/fase_3_4/tuning-v1/estados-configuraciones.csv).

### Panel reducido consolidado

TabPFN se agregó por la clave compuesta de lote y obligación, fold y etiqueta. Coincidieron exactamente las 120 claves y el panel quedó con 1.080 scores de nueve métodos. TabPFN obtuvo **ROC-AUC 0,57214 ± 0,04746** y **AP 0,61377** en el panel. SmolLM2 conservó ROC-AUC 0,39652 y Dummy 0,50000. El benchmark completo tiene sus propias 5.510 claves por modelo y su propio ranking. Los notebooks leen rutas y run IDs explícitos desde el manifiesto. [Recibo de consolidación](evidencia/fase_3_4/panel-tabpfn-v1/resultado.json) · [Tabla del panel](evidencia/fase_3_4/panel-tabpfn-v1/comparacion.csv) · [Notebook 03](../notebooks/03_baseline_candidatos.ipynb).

### Utilidad OOF bajo restricciones

Las estrategias comparten las 5.510 obligaciones, incluidos los 3.108 positivos, y el mismo límite semanal. El cupo principal admite **482 contactos** conforme a la regla de redondeo por semana.

| Estrategia al 10 % | Costo por obligación | Reducción frente a la regla | Precision@K | Recall@K | Lift |
|---|---:|---:|---:|---:|---:|
| Logística default y `logistica-27` | 1,55898 | 1,01 % | 0,63071 | 0,09781 | 1,11814 |
| `svc-16` | 1,56044 | 0,92 % | 0,62656 | 0,09717 | 1,11079 |
| TabPFN | 1,56189 | 0,83 % | 0,62241 | 0,09653 | 1,10343 |
| SVC default | 1,56407 | 0,69 % | 0,61618 | 0,09556 | 1,09240 |
| `hist_boosting-01` | 1,56987 | 0,32 % | 0,59959 | 0,09299 | 1,06297 |
| Dummy | 1,57350 | 0,09 % | 0,58921 | 0,09138 | 1,04458 |
| Regla académica | 1,57495 | 0,00 % | 0,58506 | 0,09073 | 1,03722 |
| Por importe | 1,57568 | −0,05 % | 0,58299 | 0,09041 | 1,03355 |
| HistGradientBoosting default | 1,57641 | −0,09 % | 0,58091 | 0,09009 | 1,02987 |
| Sin recordatorios | 1,69220 | −7,44 % | — | 0,00000 | — |
| Ideal con cupo | 1,42976 | **9,22 %** | 1,00000 | 0,15508 | 1,77284 |

El límite ideal es **3,71 %** de reducción con cupo del 5 %, **9,22 %** al 10 % y **22,47 %** al 20 %. La mejor reducción observada fue 0,79 %, 1,01 % y 3,06 %, respectivamente. Ninguna estrategia alcanzó el objetivo del 10 %. El cupo del 10 % se preserva como principal y en estas ventanas ese objetivo permanece matemáticamente inalcanzable. [Utilidad con los tres cupos](evidencia/fase_3_4/tuning-v1/utilidad.csv) · [Utilidad semanal](evidencia/fase_3_4/tuning-v1/utilidad-semanal.csv) · [OOF de las ganadoras](evidencia/fase_3_4/tuning-v1/oof-mejores.parquet).

### Finalistas preliminares

1. **Regresión logística default de la Fase 3.2**, run `c88f49d866be4bf2b1951c1522d899ad`. Igualó el costo semanal de `logistica-27`, con una diferencia de AUC de 0,000046, menor que la dispersión. Conserva la interpretación lineal, salida nativa en escala de probabilidad y latencia de 0,030 ms por fila en el benchmark.
2. **SVC ajustado `svc-16`**, run `365e0bb6bbf4418397267dfee80c24d2`. TabPFN tiene una AUC media 0,00029 mayor, con DE pareada de 0,00628 y menor dispersión propia. Al aplicar los criterios operativos, SVC logra menor costo al 10 % (1,56044 frente a 1,56189) y latencia de 0,905 ms por fila frente a 146,36 ms de TabPFN en las mediciones CPU. Conserva una brecha de AUC de 0,00524 y requiere el diseño de calibración temporal indicado arriba si el despliegue exige probabilidades.

La diferencia media entre los dos finalistas es 0,00348 AUC con DE pareada de 0,00551. La utilidad, estabilidad y facilidad de despliegue guían la recomendación preliminar. El panel reducido quedó fuera de la selección. [Finalistas y run IDs](evidencia/fase_3_4/tuning-v1/finalistas.json) · [Notebook 04](../notebooks/04_tuning.ipynb) · [Gráfico de hiperparámetros](evidencia/fase_3_4/tuning-v1/graficos/hiperparametros.png) · [Gráfico de generalización](evidencia/fase_3_4/tuning-v1/graficos/generalizacion.png).

## Capturas para el paquete documental

1. Git y el recibo de auditoría, con `git log --oneline -5`, el SHA de ejecución y el SHA-256 del manifiesto congelado.
2. La vista del experimento `pset4_predial_urbano` filtrada por `tags.fase = 'fase_3_4'`, con los tres padres de familia. Expandir una configuración ganadora por familia para mostrar sus tres hijos, parámetros, métricas y OOF.
3. El notebook 04 con la tabla de fallos y configuraciones, ambos gráficos y las comparaciones pareadas contra defaults. Capturar el cupo principal con los baselines, TabPFN y el piso ideal.
4. El notebook 03 con TabPFN en la tabla del panel de 120 claves y el benchmark completo en una sección separada. Mostrar las referencias de los runs y el recibo de cero ajustes adicionales.
5. En Snowsight, el historial del Query ID original del snapshot de solo lectura. En MLflow, la vista del registro sin aliases, como evidencia del alcance de esta fase. Evitar datos de autenticación en las capturas.
