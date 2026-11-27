# Fase 3.1 · Fuente analítica, EDA y preparación experimental

**Verificado el 26 de noviembre de 2026, hora de Ecuador.** Snowflake devolvió 12.000 obligaciones y 20 columnas. Se ejecutaron los dos notebooks con ese snapshot, se conservaron los tres folds y se verificó el preprocesamiento independiente de cada conjunto de entrenamiento. Quedan pendientes los experimentos y la aceptación integral. [Recibo de Snowflake](evidencia/fase_3_1/lectura-snowflake.json) · [Ejecución de notebooks](evidencia/fase_3_1/ejecucion-notebooks.json).

## Fuentes académicas revisadas

| Material | Revisión |
|---|---|
| `CD_PSet_3.pdf`, 8 páginas | EDA y features de emisión, validación temporal, comparación default, fundacional y prompting, ≥30 configuraciones por cada uno de tres candidatos, tracking, evaluación final, registro y memo de hasta 6 páginas. |
| `CD-PSet-4.pdf`, 12 páginas | Integración y correcciones, batch o en línea, API por alias, CI/CD, trazabilidad, ocho lotes como mínimo y uno con deriva, monitoreo, alertas, reentrenamiento, aprobación humana, ética, valor operativo, memo de hasta 12 páginas y video de hasta 7 minutos. |
| Retroalimentación de PSet #3 | Nota 8,3/10 y seis observaciones verificadas contra el resumen de la retroalimentación comunicado por el estudiante. El documento primario de calificación no estuvo disponible. [Matriz de observaciones y estados](cambios.md#observaciones-del-profesor-en-el-pset-3). |
| `pset_3/docs/PSet3_memo_Farinango_Andrango.pdf`, 6 páginas | Se revisó la memoria histórica conservada, incluidos el origen Parquet de los ajustes, TabPFN parcial, selección por CV y costos del hold-out. |
| Correcciones históricas | Revisadas `docs/entrega/INFORME_CIERRE.md`, `TABPFN_Y_LLM.md`, `docs/cierre/informe_final.md`, `TabPFN_atribucion.md`, `llm_justificacion.md`, `docs/v2/AUDITORIA_RUBRICA.md`, los recibos y la documentación del estudio publicado de defaults en Snowflake. Se conserva su orden cronológico, incluido que la relectura posterior nunca altera el origen de la primera entrega. |
| `PSet1_memo_Farinango_Andrango_corregido.pdf`, 5 páginas | Revisado íntegramente desde Descargas con la ruta confirmada por el usuario. Se verificaron sus diferencias frente al resumen de continuidad, en especial la regla académica, la política separada por monto y los umbrales históricos. |

Los hashes de los cuatro PDF revisados y el inventario de notebooks y corridas se guardan en el [recibo de auditoría](evidencia/fase_3_1/auditoria-academica.json).

## Auditoría de componentes históricos

El directorio `pset_3` se inspeccionó en modo lectura. Sus notebooks `01_eda`, `02_features`, `03_baseline_candidatos`, `04_tuning` y `05_seleccion` conservan salidas de ejecución auténticas y se inventariaron con sus huellas. Se revisó `src/analisis.py` para el EDA y las derivaciones, `src/pipeline.py` y `src/contratos.py` para la lista blanca, `FeatureGuard` y `ColumnTransformer`, y `partitions.json` para el corte, las claves y los folds. `src/modelos.py`, `src/experimentos.py` y `src/fundacional.py` documentan Dummy prior, regla académica, logística, RF, boosting, MLP, SVM, grillas y TabPFN. `src/tracking.py`, `docs/cierre/`, `docs/mlflow_portable/` y el estudio complementario conservan parámetros, modelos, artefactos, registry, promoción histórica y fallos.

| Evidencia histórica | Observación verificada |
|---|---|
| 396 corridas originales | 394 `FINISHED`, dos `FAILED`, 383 hijas con padre presente. Se conciliaron 396 IDs, estados, padres y 8.192 métricas con el CSV. Contiene 28 corridas iniciales, 363 de tuning, 3 del intento TabPFN y 2 finales. Origen `LOCAL_PARQUET`. Todos los tags `git.sha` conservan `UNAVAILABLE_PSET3_NOT_VERSIONED`. Tres corridas carecen de hash de código en el export. |
| 42 corridas complementarias | 36 `FINISHED`, seis `FAILED`, 39 hijas con padre presente, 715 métricas, 28 ajustes inventariados y siete comparaciones conciliadas con el CSV. Origen `SNOWFLAKE` para los 42 IDs, con tres lecturas de `PSET3_SINTETICO.EXPERIMENTOS.OBT_PREDIAL_2B7D72B7735E` y sin métricas nuevas del hold-out. Los IDs son disjuntos de los originales. `git.sha` conserva `UNAVAILABLE_WORKTREE_DIRTY` y `git.head_observed` conserva el HEAD observado, sin atribuirle el código realmente ejecutado. |
| Defaults y tuning | El grupo inicial modificaba parámetros de logística, RF, boosting y MLP. El estudio complementario registra los cinco defaults reales salvo la semilla cuando corresponde, y conserva `SVC(probability=False)`. En el PSet #3 original se probaron 90 configuraciones, 30 por logística, MLP y RF, en tres folds. El historial documenta dos paradas en el estudio complementario, por choque de parámetro de boosting y por memoria baja, con reutilización verificable de folds. |
| Fundacional y LLM | TabPFN v2, paquete 10.2.0 y Torch 2.15.0, completó el fold 2021 con AUC 0,567485 y se detuvo en el segundo por memoria. Dos estados `FAILED` se preservan. El control metodológico y la plantilla entonces escritos no produjeron una corrida LLM. |
| Registry anterior | `pset3-predial-urbano-modelo` v1 `@champion` logística (`04f5fbb56cbd4e9d82d20fb5a4e10bc2`) y v2 `@challenger` MLP (`b9c485a40e7e4ea1832414b916163c82`). El recibo histórico reproduce la AUC 0,5459667435 de champion sin ajuste. En los 2.000 casos de 2024 ambos marcaron el 100 %, con 797 FP y cero FN, costo 0,3985, igual a marcar todo. Esta fase no volvió a cargar esos modelos ni a evaluar sus predicciones. |
| Dependencias | PSet #3 declara Python 3.12, MLflow 3.18.0, conector Snowflake 5.2.0, NumPy 2.3.5, pandas 3.0.1, SciPy 1.16.3 y scikit-learn 1.7.2. Se compararon `requirements.txt`, su lock Windows y los recibos de runtime. PSet #4 usa entorno propio con Python 3.12.10, scikit-learn 1.7.2, matplotlib 3.10.7, PyArrow 26.0.1 y nbclient 0.11.0. MLflow y los paquetes de modelos pesados se reservan para el experimento futuro. |

La auditoría de los 438 metadatos es documental y contrastada con exportaciones, recibos, IDs, métricas y tablas, sin interrogar los servidores históricos ni trasladar sus corridas a un Registry nuevo. [Detalle de la auditoría](evidencia/fase_3_1/auditoria-academica.json).

## Lectura auténtica y linaje

El Bridge existente abrió una conexión de servicio como `PSET4_ETL_USER` con `PSET4_ETL_ROLE`, usando los secretos montados desde fuera del proyecto. El gate de escritura estaba cerrado. La auditoría conserva la lista de operaciones `USE`, `SELECT` y `DESCRIBE`, todas exitosas. La lectura se hizo el **26 de noviembre de 2026 a las 19:18:13 en Guayaquil** (27 de noviembre a las 00:18:13 UTC).

| Comprobación | Resultado |
|---|---|
| Tabla | `PSET4_SINTETICO.OBT.OBT_PREDIAL` |
| Query ID OBT | `01c8ae12-030a-1f57-0013-16ae000bb336` |
| Query ID ledger | `01c8ae12-030a-1fd2-0013-16ae000bd086` |
| Población | 12.000 filas, 12.000 claves únicas, 20 columnas, seis cohortes 2019–2024, 2.000 por cohorte. |
| Clases | 6.865 positivas (57,21 %) y 5.135 negativas (42,79 %). |
| Huella canónica v1 | `2b7d72b7735e63c83e8763ca131468bf0687c1ec24b100cd969de95064e69c55` |
| Huella tipificada | `7c20cd264356dcea1f7c3718f83451a352740a7bc65d5daf5b7b3ae027d298a5` |

La tabla se construyó a partir de los RAW de Kestra, las capas dbt Bronze/Silver/Gold y Spark. Cada cohorte concilió ambas huellas, su clave de partición y los IDs de ejecución RAW y de OBT con el ledger. El checkout conserva otros recibos de cada etapa en [Fase 2.4](fase_2_4.md). El Parquet `obt-snowflake.parquet` se derivó de esa lectura y tiene SHA-256 `c6b64ce3fb2a4306ad4080f8397862a90ea2f7a469aad9e7e9bd203cfc880487`. Los notebooks comprueban identidad, bytes, huellas, esquema y tamaño antes de usarlo. El orden original se restaura con las claves del archivo congelado de **emisiones**, y los movimientos congelados se usan para verificar el cálculo de etiqueta. La fixture histórica de OBT se conserva en las pruebas de aceptación. [Recibo con las seis líneas de linaje](evidencia/fase_3_1/lectura-snowflake.json) · [Snapshot autenticado](evidencia/fase_3_1/obt-snowflake.parquet).

La prueba de aceptación comparó el snapshot con la referencia histórica y obtuvo **cero diferencias por clave en las 20 columnas**. [Paridad del snapshot](evidencia/fase_3_1/paridad-snapshot.json).

## EDA y controles temporales

El primer notebook guarda tipos y nulos de las 20 columnas, balance y emisiones mensuales de la población publicada. El diagnóstico de decisiones está limitado a las 9.510 filas de desarrollo. Genera estadísticos, categorías, IQR, Z-score y matrices de Pearson y Spearman con tamaños muestrales por par.

- El importe al emitir presenta asimetría 5,29, con 682 extremos por IQR y 165 por Z. Se mantiene `log1p` y se conservan los extremos.
- Faltan 367 áreas y 190 canales en desarrollo. Se mantiene la imputación por mediana en área tras `log1p`, y una categoría explícita de nulos para canal, ajustadas en train.
- El avalúo y el importe tienen Spearman prácticamente 1,00 en la simulación. El avalúo queda excluido junto con otras representaciones redundantes.
- La proporción positiva va del 54,9 % al 57,9 % entre cohortes elegibles. Se mantienen los folds temporales y se reportará AP frente a la prevalencia correspondiente.

Los patrones describen la simulación. Como contexto agregado previamente documentado, el PSet #2 reportó una muestra técnica de 10 obligaciones y 6 movimientos, y en la auditoría de su fuente de pruebas 570.392 obligaciones, 458.287 movimientos, 254.654 títulos ausentes, 233.875 fechas de emisión en 1 de enero y 1.116 movimientos fechados en 2044. Se citan desde el PSet #1 corregido, §3.2, y el historial del PSet #2 como señales antiguas de cobertura y calidad. No se estimaron una tasa de impago municipal ni distribuciones de contribuyentes. [Notebook EDA](../notebooks/01_eda.ipynb) · [Diagnóstico completo](evidencia/fase_3_1/diagnostico-eda.json) · [Gráfico del importe](evidencia/fase_3_1/eda/desarrollo-importe.png) · [Correlaciones](evidencia/fase_3_1/eda/desarrollo-correlaciones.png).

| Partición | Train | Validación | Última maduración en train |
|---|---:|---:|---|
| Fold 2021 | 3.513 | 2.000 | 2020-12-31 UTC |
| Fold 2022 | 5.487 | 2.000 | 2021-12-31 UTC |
| Fold 2023 | 7.514 | 1.510 | 2022-12-31 UTC |

Las posiciones, claves y folds coinciden con `partitions.json`, SHA-256 `d4a7839bf9bdc17e8c000ff76bd3f0f30bbdf63347a57440caf36e394ad4ab40`. Permanecen **9.510 filas de desarrollo, 490 de embargo y 2.000 de hold-out histórico**, con corte del 1 de enero de 2024 UTC. `FeatureGuard` rechaza target, saldos, movimientos, metadatos y variables posteriores, además de pruebas de columnas duplicadas o ausentes e infinitos. La proyección es invariante al reemplazar los campos excluidos. En cada fold se contrastaron medianas, media y varianza tras imputación y vocabulario one-hot con el train. La validación perturbada con extremos y categorías inéditas conservó el estado aprendido. Las tres repeticiones independientes del preprocesamiento produjeron las mismas salidas.

El contrato preserva `log1p` de importe y área, plazo simulado, seno y coseno del mes UTC y las categorías de zona, uso y canal. La reconciliación independiente verificó saldo, pago, etiqueta, maduración y número de movimientos en **12.000 obligaciones**, con 83 eventos en día 90, 81 en día 91 y 260 reversos antes o en el corte. El día 90 es inclusivo, el día 91 da disponibilidad de la etiqueta y en esta población no quedaron etiquetas inmaduras al cierre de observación. El hold-out solo intervino al verificar identidad y describir la población publicada. [Notebook features](../notebooks/02_features.ipynb) · [Contrato y pruebas](evidencia/fase_3_1/contrato-features.json) · [Identidad de particiones](evidencia/fase_3_1/particiones.json).

## Contraste con el PSet #1 corregido

Se conserva el pronóstico al emitir, con horizonte de 90 días y revisión humana de recordatorios preventivos. El documento corregido propone inferencia batch diaria y revisión semanal. Es una cadencia de diseño. La decisión en línea solo sería preferible si la acción debiera tomarse en el instante de una emisión. Se mantiene la API exigida por PSet #4.

La regla de referencia del memo es la sigmoide basada en log-importe estandarizado y seno del mes, a la que se suman una política pura por monto y una referencia sin recordatorios. El 0,70 era inicial e hipotético. El 0,36 del champion corresponde a un resultado histórico sin cupo. La selección nueva decidirá el cupo y las reglas operativas usando desarrollo y conservará la evaluación independiente para el final. El costo `FP=1`, `FN=3` y la reducción objetivo del 10 % son hipótesis académicas. Se desconoce la capacidad efectiva y la regla municipal de priorización. [Protocolo de utilidad](protocolo_experimental_pset4.md#evaluación-independiente-y-utilidad).

## Matriz de requisitos académicos

| Requisito | Implementación o diseño | Evidencia de aceptación |
|---|---|---|
| PSet #3 §§1–3 · OBT, EDA, features, preparación y CV | Lector Bridge, diagnósticos, `FeatureGuard`, `ColumnTransformer` y fechas congeladas. | **Verificado.** Recibo de Snowflake, notebooks, diagnósticos, contrato y folds. |
| PSet #3 §4 · MLflow y SHA | Tracking local aislado propuesto, parámetros, métricas, artefactos y manifiesto de fuente. | **Pendiente.** Git limpio, tracking, export completo y carga limpia del alias. |
| PSet #3 §§5–6 · Baselines y candidatos | Dummy y regla, cinco convencionales con defaults, TabPFN en tres folds y prompting auténtico. | **Pendiente.** Scores por clave, preflights, fallos, brecha, tiempos y tabla comparativa. |
| PSet #3 §§7–8 · Tuning, selección y memo | ≥90 configuraciones y evaluación independiente de dos finalistas, con costo bajo capacidad. | **Pendiente.** CSV/Registry, modelos con firmas, memo conciso con evidencias y prueba limpia de reproducción. |
| PSet #4 §§1–4 · Despliegue, API, CI/CD, versiones | Batch diario y revisión semanal; diseño de linaje, firma, promoción y fallback. | **Fase posterior.** API, CI/CD, logs de predicción, rollback, prueba de alias y valor por versión. |
| PSet #4 §§5–7 · Lotes, deriva, alertas, reentrenamiento | Etiqueta al día 91 y linaje permiten operación diferida. | **Fase posterior.** Ocho lotes o más, uno con deriva inducida, panel, alerta, aprobación, reentrenamiento, comparación y decisión. |
| PSet #4 §§8–9 · Ética y resultado de negocio | Protocolo bajo cupo, costos, análisis por grupo, revisión humana y respaldo. | **Fase posterior.** Reporte de costo por lote, rendimiento por subgrupo, criterios de retirada e interruptor de respaldo demostrados. |
| PSet #4 §§10–11 · Proyecto integrado y comunicación | `pset_4` es la raíz, se conserva el linaje desde Gold y se registran las correcciones en `docs/cambios.md`. | **Parcial.** OBT y análisis integrados. Reproducción desde cero, recorrido completo, memo, presentación de 10–12 diapositivas y video final pendientes. |

## Reproducción y archivos

Desde la raíz aprobada `pset_4`, con Python 3.12, el Bridge saludable y el gate cerrado, una extracción nueva se puede hacer en un directorio vacío dentro de la raíz. El comando por defecto escribe el recibo y el Parquet en `docs/evidencia/fase_3_1/` cuando no existe un snapshot allí. Para conservar el original, se puede pasar `--directorio .runtime/lectura-analitica` a una nueva extracción y validar esa carpeta mediante `src.analitica.load_snapshot(Path(...))`. Para repetir los dos notebooks tal como están entregados se utiliza el snapshot registrado en el directorio de evidencia.

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements-analitica.txt
& .\.venv\Scripts\python.exe -B infra/ejecutar_notebooks.py
```

En Linux los comandos equivalentes invocan `.venv/bin/python`. La extracción nueva se inicia con `python -B -m infra.extraer_obt --directorio .runtime/lectura-analitica`, con la configuración externa de Compose descrita en [operación](operacion.md). La repetición local de los notebooks abre dos kernels propios y deja sus salidas y estadísticas de ejecución guardadas.

- Lector y validación de fuente en `ingesta/leer_obt.py`, `infra/extraer_obt.py` y `src/analitica.py`.
- Preprocesamiento en `src/preprocesamiento.py` con la proyección existente de `src/pipeline.py`. Dependencias y ejecución en `requirements-analitica.txt` e `infra/ejecutar_notebooks.py`.
- Notebooks y sus salidas en `notebooks/`. JSON de auditoría, lectura, particiones, EDA, features y recursos, el Parquet autenticado y cuatro gráficos en `docs/evidencia/fase_3_1/`.
- Matriz de observaciones en `docs/cambios.md` y diseño de comparación, tuning, Git, MLflow y utilidad en [protocolo experimental](protocolo_experimental_pset4.md).

## Incidencias y pendientes

- La primera comprobación auxiliar de Docker por consola restringida recibió `permission denied`. Con la autorización del entorno se completaron el acceso al Bridge y el preflight. Los cuatro contenedores estaban `healthy` y Kestra marcó 81,42 % antes de la lectura y 81,49 % en el preflight posterior. El host disponía de 4,10 GiB, por debajo de los 6 GiB propuestos para probar TabPFN. [Medición conservada](evidencia/fase_3_1/recursos.json).
- Los notebooks originales de esta fase terminaron correctamente. El ejecutor inicial emitió un aviso de procesos de kernel al finalizar. Se ajustó el cierre explícito de cada kernel y se repitieron las ejecuciones locales.
- El PDF corregido del PSet #1 no aparecía en la primera búsqueda. Tras recibir la ruta exacta, se encontró y revisó completo. Las seis observaciones se documentan con el resumen del usuario como fuente.
- Siguen pendientes de la Fase 2.5 el despliegue de `reconciliar` en el entorno activo, el `dbt build` definitivo, la reproducción integral en limpio y las evidencias gráficas de interfaz. Las visualizaciones EDA de esta fase son una evidencia distinta.
- Quedan pendientes entrenamiento, TabPFN y prompting LLM, tuning, evaluación independiente, utilidad bajo cupo, registro nuevo, memo y despliegue del proyecto final. Aquí se cerró la preparación. Se trabajó en `pset_4`, con la lectura autenticada y preprocesamiento como únicas operaciones analíticas nuevas. Los históricos, Snowflake publicado y sus cohortes, servicios y volúmenes se conservaron. No hubo acceso a SQL Server municipal, commit ni push.
