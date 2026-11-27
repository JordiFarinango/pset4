# Observaciones del profesor en el PSet #2

| Observación registrada en la auditoría | Corrección y archivos asociados | Estado de verificación |
|---|---|---|
| **Kestra · 4.** Calendario inactivo, backfill de planificación y retry sin ensayo de recuperación. | Flujo con cola, retry, carga programada y recuperación secuencial desde el ledger. La Fase 2.5 separa publicación y verificación. `kestra/ingesta.yml`, `ingesta/verificar_snowflake.py`. | Retry, carga programada y backfill verificados en la Fase 2.4. Recuperación sin escrituras, comprobada en aislamiento. Validación de inventario de solo lectura sobre las seis publicaciones. |
| **Calidad · 8.** La muestra procesada fue 10/6. | Diagnóstico de completitud, claves, referencias, importes, tiempo y saldos. `tests/diagnosticar_calidad.py`, `docs/calidad_fase_2_5.md`. | 12.000 obligaciones y 18.988 movimientos conciliados. Las 15 CTE de Snowflake coincidieron tras corregir dos falsos negativos. |
| **dbt · 7,5.** 113 tests ejecutados sobre 10 registros. | Vistas acumulativas y nueve controles aplicables al dominio sintético. `dbt/models/`, `dbt/tests/`. | Cinco `dbt build` reales en la Fase 2.4, cada uno con 8 modelos y 9 pruebas. Las expresiones corregidas de `calidad_y_grano` se probaron en CTE aisladas. |
| **Esquema estrella · 6,5.** Faltaba detallar roles, claves compuestas y diccionario de códigos. | Dos hechos, dos roles de fecha y contexto sintético. El modelo descriptivo diferencia PK de RAW, clave lógica Gold y FK a obligaciones. `dbt/models/schema.yml`, `docs/contrato_datos.md`, `docs/arquitectura.md`. | 2.425 fechas, 36 contextos y 18.988 claves lógicas de movimiento. Los manifiestos históricos se conservan como recibos de lo ejecutado. |
| **Spark y OBT · 6.** Faltaba volumen representativo y transferencia automática. | OBT construida desde Gold tipado, con etiqueta temporal y conciliación por clave. `spark/`, `tests/reconciliar_aceptacion.py`. | 12.000 claves OBT, cero diferencias y hold-out histórico preservado. El paquete incorpora los Parquet originales de intercambio. |
| **Infraestructura · 5.** Worker con .NET, VPN, PowerShell y Docker Desktop. | Ejecutores Linux, secretos externos, comandos Python y protocolo de Compose. `infra/operar.py`, `infra/compose_local.py`, `docs/operacion.md`. | Compose, YAML, imagen y HTTP comprobados en aislamiento. La reproducción con escritura en otro host y destino preparado sigue pendiente. |
| **Documento técnico · 6.** Frecuencia efectiva y volumen representativo sin evidencia. | Diagramas, decisiones batch y de modelo dimensional, diagnóstico y evidencia autónoma. `README.md`, `docs/arquitectura.md`, `docs/fase_2_5.md`. | Manifiesto y ZIP verificados sin servicios. Capturas de interfaz, video y documento académico final pendientes. |

Las calificaciones y el alcance de cada observación proceden de la matriz de la auditoría aprobada «Auditar PSet #2 para PSet #4».

[Evidencias auténticas y alcance de la Fase 2.2](fase_2_2.md).

## Cierre de la Fase 2.3

Tras el alta administrativa se autenticó el usuario de servicio en la cuenta confirmada. La primera carga `3CNwWBBbl7qeKB0TrEVklg` y la repetición `67HmMdvaYQ7ZnTUs9Pzodh` terminaron con `SUCCESS`. Los conteos, las huellas y la única fila de ledger coincidieron. La repetición reutilizó RAW y OBT y conservó el linaje de la primera publicación. [Informe definitivo](fase_2_3.md) · [Evidencia de idempotencia](evidencia/fase_2_3/idempotencia.json).

## Cierre de la Fase 2.4

Kestra verificó el retry `705LCQz6Gyh5XtDwexzbGk`, la carga programada `1YnebOsIoQCk61Rb53TJXO` y el backfill `4w46aObHGmlZx010yRfoOQ`. La relectura independiente confirmó seis filas de ledger y las huellas canónicas originales de RAW y OBT. Permanecieron intactos el linaje y el contenido de 2019. [Informe y matriz](fase_2_4.md) · [Relectura final](evidencia/fase_2_4/poblacion-final/resultado.json) · [Huellas canónicas](evidencia/fase_2_4/consultas-captura.json).

## Cierre de la Fase 2.5

La recuperación de verificaciones pendientes conserva el ledger de Snowflake. El paquete contiene 25 respuestas HTTP históricas y 15 Parquet originales recobrados, además de las evidencias preexistentes y las comprobaciones posteriores. El ZIP aplica sanitización a las copias y permite validación sin servicios. [Informe](fase_2_5.md) · [Diagnóstico](calidad_fase_2_5.md) · [Manifiesto](evidencia/fase_2_5/manifiesto.json).

## Decisiones para PSet #4

- Se conserva el contrato analítico de 20 campos, el grano por obligación, la regla de 90 días y las ocho features de emisión del PSet #3. La fuente del recorrido es el detalle sintético de obligaciones y movimientos.
- La proyección sintética conserva los importes históricos y fija decimales exactos en tránsito y destino. El cotejo de aceptación restituye los dtypes de la huella v1.
- La OBT de las seis cohortes se reconstruyó desde Gold. El Parquet histórico de OBT se utiliza en pruebas de aceptación.

## Observaciones del profesor en el PSet #3

Nota oficial **8,3/10**. La matriz recoge las seis observaciones según el resumen de la retroalimentación oficial facilitado por el estudiante. La aceptación de cada corrección se limita a la evidencia indicada.

| Observación | Corrección y archivos | Estado en la Fase 3.1 |
|---|---|---|
| **EDA y features · 7/10.** El análisis parte del simulador y sus patrones no prueban el comportamiento municipal. | Lector de servicio en `ingesta/leer_obt.py`, fuente autenticada y notebooks `01_eda.ipynb` y `02_features.ipynb`. Se distinguen el perfil de población, el diagnóstico de desarrollo y el contexto municipal agregado. | Verificado sobre la OBT integrada de Snowflake. La población sigue siendo sintética. [Recibo](evidencia/fase_3_1/lectura-snowflake.json) · [EDA](evidencia/fase_3_1/diagnostico-eda.json). |
| **Líneas base y candidatos · 7,5/10.** TabPFN se evaluó en un fold y faltó el LLM mediante prompting. | El protocolo exige el fundacional en tres folds completos y un LLM generativo con prompt congelado, ejemplos solo de train y validación de salida. | Diseño y preflight verificados. Pendiente ejecutar ambos y completar la comparación homogénea. [Protocolo](protocolo_experimental_pset4.md) · [Recursos](evidencia/fase_3_1/recursos.json). |
| **Hiperparámetros · 8,5/10.** Faltó justificar la grilla acotada frente a una búsqueda aleatoria. | El protocolo explica cuándo conviene enumerar un espacio pequeño y cuándo muestrear parámetros continuos en escala logarítmica. Define ≥30 configuraciones únicas por cada uno de tres elegibles y el log de los tres folds. | Justificación documentada. Tuning nuevo pendiente. [Protocolo](protocolo_experimental_pset4.md#tuning-y-selección). |
| **MLflow · 9/10.** Git aparece como `UNAVAILABLE`. | Propuesta de repositorio propio, preflight de `HEAD` y árbol limpio, tracking aislado y SHA real con linaje por run. Se preservan los tags históricos originales. | Ausencia de Git local comprobada. Inicialización, commit revisado y tracking de corridas nuevas pendientes. [Auditoría](evidencia/fase_3_1/auditoria-academica.json) · [Git y tracking](protocolo_experimental_pset4.md#git-tracking-y-artefactos-propuestos). |
| **Selección y negocio · 8/10.** Se marca el 100 % sin mejorar la estrategia de marcarlas todas. | Comparación pareada bajo el mismo cupo semanal, costos y meta académicos del PSet #1 corregido, regla académica, política por monto y opción sin recordatorios. | Protocolo documentado. Evaluación de utilidad y mejora sobre el baseline pendientes. [Utilidad](protocolo_experimental_pset4.md#evaluación-independiente-y-utilidad). |
| **Reproducibilidad · 7/10.** Reproducir el entrenamiento desde la OBT declarada y simplificar el memo. | La lectura verifica tabla, rol, query ID y huellas. Los dos notebooks usan ese snapshot y guardan salidas. El memo final concentrará decisión, resultado y limitación, con recibos y detalle en anexos. | Reproducción analítica verificada en el host actual. Entrenamiento desde esa OBT, reproducción integral limpia y memo académico final pendientes. [Informe](fase_3_1.md) · [Ejecución](evidencia/fase_3_1/ejecucion-notebooks.json). |

### Decisiones del PSet #1 corregido incorporadas

- Alcance de predial urbano simulado y saldo al cierre inclusivo del día 90, disponible el día 91. Se corrige la mención previa a 80 días y se conserva la trazabilidad a una obligación. La anulación legal queda sujeta a validar otra fuente y su vigencia.
- Operación batch diaria y revisión humana semanal como diseño del prototipo. La estrategia bajo capacidad limitada incorpora la regla académica existente, una referencia por monto y la opción sin recordatorios. El umbral operativo queda para validación en desarrollo.
- Se adopta ROC-AUC como métrica técnica y costo simulado `(FP + 3 × FN) / N` por obligación, con meta académica de reducirlo al menos 10 % frente a la regla de referencia cuando el costo de esta sea positivo. El cupo y las ponderaciones se manejarán como supuestos académicos. [Contraste con el memo y protocolo](fase_3_1.md#contraste-con-el-pset-1-corregido).

## Fase 3.2 · Versionado y comparación inicial

- Consolidación de la extracción Snowflake, huellas, ocho features y tres folds. Se corrige la presentación del cuarto hallazgo de EDA y se conserva el contenido estadístico original.
- `pset_4` cuenta con Git independiente, auditoría de archivos para publicación futura y MLflow aislado. El código de comparación conserva parámetros por defecto y registra la semilla por fold, la procedencia, parámetros, scores OOF, advertencias y métricas. [Informe de fase](fase_3_2.md).
- Se fija antes de los ajustes un cupo semanal principal del 10 % con sensibilidad al 5 % y 20 %. El piso teórico de costo identifica si la meta académica es compatible con ese cupo y la regla de negocio. Las capturas planificadas de las fases 2.3 y 2.4 ya fueron tomadas y revisadas externamente y quedan para incorporar al paquete final.
- Se completaron los 21 folds previstos bajo SHA `38dfa2b134732ae84f2cee5096055e5b5a7ae067`. MLflow conserva los 28 runs completos y cinco fallidos del intento inicial. La logística lideró el ranking provisional y redujo el costo OOF un 1,01 % al cupo principal. El límite ideal al mismo cupo fue 9,22 %. [Resultados y evidencias](fase_3_2.md#resultado-verificado-el-26-de-noviembre-de-2026).

## Fase 3.3 · Resolución de la observación sobre candidatos

| Observación del PSet #3 | Corrección | Evidencia y alcance |
|---|---|---|
| TabPFN solo en un fold | TabPFN V2 CPU completó los tres folds completos con una configuración y límites uniformes. | 5.510 claves OOF y ROC-AUC media 0,567277. Se conserva un intento previo fallido por tiempo proyectado. [Benchmark](fase_3_3.md#benchmark-completo-de-tabpfn). |
| Faltaba prompting de un LLM | SmolLM2 generó 30 respuestas de ensayo y 120 de validación. La comparación común usa las mismas 40 claves por fold. | Cobertura 120/120 y ROC-AUC media de 0,39652 frente a Dummy de 0,50000. El panel tiene su propio ranking. [Prompts y comparaciones](fase_3_3.md#prompting-auténtico--panel-temporal-de-120-claves). |

La Fase 3.3 conserva las 33 corridas anteriores, registra los SHA efectivos y deja separados los dos experimentos. El costo de TabPFN se evaluó bajo el cupo principal del 10 % y se conserva el límite ideal del 9,22 %. El tuning, la evaluación independiente y la promoción quedan para otra fase.

## Fase 3.4 · Tuning y selección preliminar

| Observación del PSet #3 | Corrección | Evidencia y alcance |
|---|---|---|
| Justificar grilla acotada frente a búsqueda aleatoria | Se congelaron grillas de logística e HistGradientBoosting y búsqueda aleatoria log-uniforme reproducible para SVC. | 90 configuraciones convencionales y 270 ajustes verificados. El tuning de TabPFN requiere presupuesto aparte para cumplir literalmente el ranking general. [Informe](fase_3_4.md#elegibilidad-y-enunciado-académico). |
| Comparación de candidatos y resultados de negocio | TabPFN se incorporó al panel por clave a partir de OOF. Se compararon defaults, ajustes, baselines y piso ideal bajo los mismos cupos. | 120 claves en el panel y benchmark completo separado. La meta del 10 % conserva su límite matemático de 9,22 % al cupo principal. [Resultados](fase_3_4.md#resultados-verificados-el-26-de-noviembre-de-2026). |
| Trazabilidad y selección | Corridas jerárquicas con el mismo SHA, manifiesto, snapshot y folds. Comparación pareada y dos finalistas con identificadores explícitos. | Logística default y SVC `svc-16`. La calibración de SVC y la evaluación independiente siguen pendientes, con aliases del Registry vacíos. [Finalistas](fase_3_4.md#finalistas-preliminares). |

## Fase 3.5 · Evaluación independiente, selección y Registry

- Se calibró SVC con subventanas temporales y etiquetas maduras y se evaluaron las probabilidades nativas de logística. Los dos ajustes definitivos usaron 9.510 filas de la OBT autenticada de Snowflake bajo el SHA `e16a664a8d737ee056d7598cbacfc6f078da5276`. Se preservaron las 403 corridas previas y los tres fallos técnicos nuevos. El CSV final contiene 411 corridas. [Calibración y trazabilidad](fase_3_5.md#calibración-temporal-en-desarrollo) · [Exportación MLflow](corridas.csv).
- Se evaluaron una sola vez 4.000 obligaciones sintéticas de 2025–2026, con predicciones selladas antes de abrir las etiquetas. Los dos finalistas redujeron el costo 1,56 % al cupo principal del 10 %, cuyo límite ideal era 9,36 %. Logística se eligió por su menor variación de ROC-AUC entre cohortes después del empate de costo. [Manifiesto](evidencia/fase_3_5/manifiesto-reserva.json) · [Evaluación y decisión](fase_3_5.md#evaluación-independiente-y-selección).
- MLflow reprodujo 4.000 scores por alias con diferencia máxima 0,0 y cero reajustes. `champion` es logística v1 y `challenger` es SVC v2. Se validó el contrato preliminar y se probó el respaldo de regla académica mediante un fallo simulado. Los efectos operativos reales siguen deshabilitados. Quedan las capturas indicadas y el tuning literal de TabPFN sigue diferido. [Notebook ejecutado](../notebooks/05_seleccion.ipynb) · [Registry](evidencia/fase_3_5/registro-y-reproduccion.json) · [Capturas](fase_3_5.md#capturas-auténticas-requeridas).

## Fase 4.1 · API, Snowflake y entrega local

- FastAPI valida las ocho features y carga el champion auténtico desde MLflow. La recomendación individual y la priorización semanal se probaron como comportamientos distintos. [Informe](fase_4_1.md).
- El esquema académico guarda predicciones por UUID con escritura serializada. Tres solicitudes concurrentes y el reintento conservaron una sola fila en Snowflake. También se releyó una predicción de respaldo. [Concurrencia y relectura](evidencia/fase_4_1/api-persistencia.json).
- Se verificaron el ciclo v1 → v2 → v1 sin reconstrucción durante la prueba, el respaldo automático y manual, los aliases originales y los seis servicios saludables. Pasaron 14 pruebas Linux. CI y CD quedan pendientes de ejecución remota. [Rollback](evidencia/fase_4_1/aliases-y-respaldo.json) · [Pytest](evidencia/fase_4_1/pytest-linux.xml).

## Fase 4.2 · Simulación académica de producción

- Se congelaron ocho lotes semanales de 2027, con 384 claves distintas de entrenamiento y evaluación. El lote 08 incorpora los cambios de área y oportunidades de pago predeclarados. [Manifiesto](evidencia/fase_4_2/manifiesto.json).
- Kestra completó la ejecución y su repetición. El lote inicial recuperó una pérdida de respuesta posterior al COMMIT. Snowflake conservó claves, huellas y ledger. Se confirmaron 384 targets diferidos y el bloqueo anticipado. [Idempotencia](evidencia/fase_4_2/idempotencia.json) · [Maduración](evidencia/fase_4_2/maduracion.json).
- Al cupo del 10 %, el champion redujo 2,71 % el costo frente a la regla sobre la población simulada. Se conservaron aliases, exportación, notebook y serie para monitoreo. [Informe](fase_4_2.md) · [Predicciones CSV](predicciones.csv).

## Fase 4.3 · Monitoreo, deriva y tablero

- Se congeló la política de monitoreo antes de ejecutar. Se evaluaron ocho lotes maduros contra 9.510 filas de desarrollo con PSI, KS, chi-cuadrado, Holm e intervalos de ROC-AUC. [Informe](fase_4_3.md).
- Kestra publicó ocho lotes y 21 alertas en Snowflake. La repetición conservó huellas y ejecución original. La deriva de área del lote 08 quedó visible junto con las señales estacionales y el 503 controlado. Cero lotes habilitaron revisión de reentrenamiento. [Relectura](evidencia/fase_4_3/verificacion-persistencia.json).
- Se verificaron seis pruebas, el tablero Streamlit con consultas auténticas y los aliases aprobados. [Tablero](evidencia/fase_4_3/tablero-apptest.json) · [Métricas](monitoreo.csv) · [Alertas](alertas.csv).

## Fase 4.4 · Reentrenamiento y pausa humana

- Se congeló la población de 2028–2029 y el criterio de promoción antes de generar. El disparador por desempeño cerró sin ajuste pese a deriva persistente. [Protocolo y ejecución](fase_4_4.md).
- Kestra ejecutó el calendario real, reajustó la logística con 1.600 etiquetas maduras y comparó v1 y v3 en las mismas 400 obligaciones reservadas. La diferencia de costo fue +0,020 para v3 y el candidato incumplió el criterio de promoción. [Comparación](evidencia/fase_4_4/calendario-comparar.json).
- MLflow conserva v1 como champion y v3 como challenger. El flujo queda en `PAUSED` para decisión humana. Se actualizaron el tablero y los CSV con trazabilidad y preservación del inventario previo. [Reentrenamientos](reentrenamientos.csv) · [Pausa](evidencia/fase_4_4/kestra-calendario.json).

- El rechazo humano se recuperó en Kestra ejecutando únicamente el registro pendiente. Snowflake y MLflow confirman el rechazo original, con identidad ausente en la salida de la pausa. FastAPI conserva champion v1 y v3 sigue como challenger. [Cierre](evidencia/fase_4_4/cierre-rechazo.json).

## Fase 4.5 · Verificación de observaciones y entrega

| Antecedente | Cierre comprobado | Límite conservado |
|---|---|---|
| PSet #1 corregido | Horizonte de 90 días, día 91, batch diario, revisión humana semanal, costos académicos y comparación con regla y monto. Umbral individual 0,54 y cupo semanal 10 % se evaluaron por separado. [Memo corregido](historial/PSet1_memo_Farinango_Andrango.pdf) · [Pitch](historial/PSet1_pitch_Farinango_Andrango.pdf). | La reducción de costo fue 2,71 % en producción simulada. La meta del 10 % sigue abierta. La anulación legal y la operación municipal requieren otra fuente y validación. |
| PSet #2 · Kestra, calidad, dbt, estrella, Spark, infraestructura y documento | La carga programada, el backfill y el retry se verificaron en la Fase 2.4. La reconciliación de seis cohortes, las pruebas corregidas de dbt y Spark se reprodujeron en un proyecto aislado. El Compose canónico preservó los diez servicios productivos del ejercicio. [Memo](historial/PSet2_memo_Farinango_Andrango.pdf) · [Cierre de integración](fase_4_5.md). | El ensayo aislado publicó solo vistas de dbt en la base nueva y conservó los objetos originales. El arranque completo con volúmenes vacíos en otro host queda por demostrar. |
| PSet #3 · Seis observaciones | La EDA y el ajuste usaron la OBT leída desde Snowflake. TabPFN cubrió tres folds y el LLM produjo 120 scores en el panel común. La búsqueda acotada y la aleatoria están justificadas. MLflow verificó SHA y linaje, y el 10 % de cupo permitió comparar políticas sin marcar todas las obligaciones. El memo final y los notebooks quedaron listos. [Memo](historial/PSet3_memo_Farinango_Andrango.pdf) · [Selección](fase_3_5.md) · [Trazabilidad](evidencia/fase_4_5/trazabilidad.json). | TabPFN conserva una sola configuración y queda pendiente el tuning literal. Las seis observaciones se registraron según el resumen confirmado, con nota 8,3/10. Los beneficios se refieren a la simulación. |

La Fase 4.5 validó la estructura exigida, cinco exportaciones, siete notebooks y pruebas automáticas. El reajuste por calendario queda registrado como rechazo y champion v1. El rollback técnico de la Fase 4.1 se conserva como prueba separada. [Matriz final](matriz_cumplimiento.md) · [Procedimiento de demostración](demo_7_minutos.md).

Los parches de dependencias se verificaron mediante pruebas, relectura autenticada y un dbt build contra la base aislada. Por decisión del usuario, la construcción y validación de las dos imágenes finales queda como pendiente de publicación. [Auditoría](fase_4_5.md#cierre-académico-y-publicación).

## Fase 4.6 · Preparación de la publicación

Bridge se reconstruyó desde `infra/Dockerfile.bridge`. La imagen pasó la sonda HTTP, validó 2.000 obligaciones y 3.229 movimientos de 2019 y releyó el ledger académico con el rol de servicio. El host tenía 5,42 GiB libres al iniciar el build de Bridge y unos 1.006 GiB disponibles en disco. El build de FastAPI se completó posteriormente desde `api/Dockerfile` con 5,01 GiB libres al inicio. El contenedor de prueba cargó champion v1 desde MLflow y respondió 200 a una predicción válida y 422 a una entrada inválida. La persistencia estuvo deshabilitada durante la prueba. El arranque limpio completo queda pendiente por el margen de RAM del host y la presión observada en Kestra. Los diez servicios existentes permanecieron saludables y conservaron sus volúmenes.

El gráfico del memo y la presentación contiene el ajuste por calendario y el rechazo registrado en 2029-t2, con costo de 1,885 para v1 y 1,905 para v3. Los aliases permanecen en champion v1 y challenger v3.

CI ejecuta pytest y construye Bridge y API en secuencia. CD toma el SHA de CI exitoso en un push a `main` de este repositorio. Compose resolvió esa referencia GHCR de prueba para la API y tres workers. La ejecución remota y el paquete publicado se pueden verificar en los enlaces del repositorio. La evidencia de prueba local registra el SHA de código anterior al commit documental y el identificador de la imagen local. [GitHub Actions](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_run) · [Uso de GHCR desde Compose](../README.md#arranque).

[FastAPI final y aliases](evidencia/fase_4_6/api-final-publica.json) · [Repositorio](https://github.com/JordiFarinango/pset4) · [Actions](https://github.com/JordiFarinango/pset4/actions) · [Paquete de la API](https://github.com/JordiFarinango/pset4/pkgs/container/pset4%2Fapi).

## Cierre del ensayo aislado 4.7A

- Dos lotes maduros confirmaron pérdida de desempeño y dispararon un único ajuste. Kestra recuperó el error de entrada y el HTTP 409 de la decisión, con aprobación persistida en Snowflake.
- MLflow y FastAPI aislados quedaron en champion v2. El costo de hold-out bajó de 1,314 a 1,178 y el Brier subió de 0,279 a 0,319. El original conserva champion v1 y challenger v3 rechazado.
- Entrega: informe de 4.7A, exportaciones aisladas, capturas de Kestra y API, guion de 6:55. Se conservan las limitaciones de TabPFN y del arranque limpio completo.
