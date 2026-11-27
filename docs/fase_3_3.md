# Fase 3.3 · Modelo fundacional y prompting generativo

La comparación reutiliza el snapshot autenticado de `PSET4_SINTETICO.OBT.OBT_PREDIAL`, Query ID `01c8ae12-030a-1f57-0013-16ae000bb336`, ocho características de emisión y folds 2021 a 2023. El cupo académico principal se mantiene en 10 %, con sensibilidad de 5 % y 20 % y costo `(FP + 3 × FN) / N`. En las ventanas OOF originales, el límite ideal del cupo principal fue **9,22 %**, por debajo del objetivo del 10 %. Se conservan el hold-out de 2024, el generador y las etiquetas. [Resultados convencionales de la Fase 3.2](fase_3_2.md).

## Configuraciones y límites predeclarados

La configuración experimental está fijada en [`config/fase_3_3.json`](../config/fase_3_3.json). Cada run nuevo del experimento `pset4_predial_urbano` en `127.0.0.1:5004` registra SHA de Git, hashes de código, configuración y datos, query ID de Snowflake y ejecuciones ELT. Las 33 corridas anteriores y sus dos commits se conservan.

### Preflight y operación

La primera medición dio 5,47 GiB libres. El reintento, después de liberar recursos del host, dio 7,33 GiB disponibles, 6 núcleos físicos, 12 hilos, 4.096 MiB de VRAM total y cinco servicios saludables. El engine Docker tenía 12 CPU y 9,65 GiB visibles. Se exigen 6 GiB de RAM libre antes de cada fold de TabPFN y 5 GiB antes de iniciar el LLM local. Durante la ejecución se conserva una reserva de 3 GiB en el host y se limita el RSS a 3 GiB, con mediciones cada segundo y verificación periódica de Docker. Se usa un solo proceso pesado a la vez. [Preflight tras liberar recursos](evidencia/fase_3_3/preflight-inicial.json).

El snapshot permite separar el análisis de los servicios ETL. Si el margen cae por debajo del mínimo, primero se liberarán recursos del host sin interrupción de ingesta. Un mantenimiento del ETL requeriría autorización, comprobar ejecuciones activas y coordinar su agenda. Con la configuración aprobada de Compose, `docker compose stop -t 60 kestra bridge spark postgres` y `docker compose start postgres bridge spark kestra` conservan los volúmenes. `docker compose ps` verifica recuperación y salud. MLflow usa un Compose separado y permanece disponible. Spark y Bridge usaban aproximadamente 123 MiB y 73 MiB cada uno en la medición, de modo que su detención por sí sola aportaría poco. En esta fase se mantienen activos.

### TabPFN V2

El checkpoint `tabpfn-v2-classifier-finetuned-zk73skhh.ckpt` de 29.009.539 bytes se coteja por SHA-256 `cf8c519c01eaf1613ee91239006d57b1c806ff5f23ac1aeb1315ba1015210e49`. El paquete instalado es TabPFN 10.2.0 con Torch 2.15.0+cpu. Se reutiliza ese entorno histórico exclusivamente en lectura, con código, caches y salidas en `pset_4`. Torch CPU no puede usar CUDA aunque `nvidia-smi` reconozca la GTX 1650 de 4 GiB. La compatibilidad de 7.514 ejemplos se distingue del presupuesto real de memoria y cómputo.

La implementación instalada admite hasta 10.000 filas para V2 y pone un límite predeterminado de 1.000 en CPU. La opción documentada `allow_cpu_large_dataset` habilita el intento local, tal como en el ensayo histórico, con reserva, monitor y límite de tiempo de 900 s por fold. `low_memory` evita el cache persistente `fit_with_cache` anterior. Se usa un estimador, dos hilos CPU, un trabajo de preprocesamiento y `memory_saving_mode=True`. Los tamaños de entrenamiento son 3.513, 5.487 y 7.514. El primer intento con lotes de 64 se detuvo tras procesar 192 de 2.000 predicciones en unos dos minutos, con una proyección por encima del tiempo disponible. El segundo intento fija lotes de **predicción** de 512 para los tres folds y conserva los límites de memoria y tiempo. La única diferencia de configuración entre folds es la semilla. El cambio de tamaño se decidió por latencia y memoria observadas antes de calcular métricas del primer intento. [Proyecto y documentación de TabPFN](https://github.com/PriorLabs/TabPFN) · [Licencia de los pesos V2](https://huggingface.co/Prior-Labs/TabPFN-v2-clf/blob/main/LICENSE.txt).

**Built with PriorLabs-TabPFN.** Los pesos V2 llevan Prior Labs License 1.1 y se conservan fuera de Git. Una GPU de laboratorio con 8–12 GiB de VRAM como presupuesto inicial permitiría verificar los tres folds con una instalación CUDA compatible. Se medirían GPU y RAM con el fold mayor antes de comprometer tiempos. Otra opción fundacional genuina es TabICLv2, que se diseñó para manejar esas cardinalidades y admite descarga y offloading según la versión. Su evaluación sería un nuevo candidato y requiere su propia revisión de versión, licencia, pesos y recursos. [Implementación oficial de TabICLv2](https://github.com/soda-inria/tabicl).

### LLM local

SmolLM2‑360M‑Instruct Q8_0, revisión `593b5a2e04c8f3e4ee880263f93e0bd2901ad47f`, ocupa 386.404.992 bytes y tiene licencia Apache 2.0. Su SHA-256 es `48ab3034d0dd401fbc721eb1df3217902fee7dab9078992d66431f09b7750201`. El motor `llama.cpp` b12800 (`47d6192fc`) para Windows x86_64 CPU se fija por los hashes del ZIP y el binario. El motor escucha solo en `127.0.0.1`, sin GPU, dos hilos y contexto de 2.048 tokens. Las descargas se anuncian antes de ejecutarlas y se verifican por hash. Ningún prompt sale del host. [Modelo oficial](https://huggingface.co/HuggingFaceTB/SmolLM2-360M-Instruct-GGUF/tree/593b5a2e04c8f3e4ee880263f93e0bd2901ad47f) · [Motor b12800](https://github.com/ggml-org/llama.cpp/releases/tag/b12800) · [API de salida estructurada](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md).

Los prompts toman solo ocho características de emisión, con cuatro ejemplos por clase del train correspondiente. Los ejemplos, su orden, el mensaje y la configuración de inferencia están congelados. Por fila se conserva la solicitud enviada, respuesta real, latencia, validación y razón de salida. Se permite un reintento por error de formato. El ensayo usa 30 casos del train ajenos a los ejemplos. Si `p95 × 5.510` supera 1.200 s, se usa el panel predeclarado de 40 claves por fold. La selección es proporcional al mes UTC por restos mayores y SHA de la clave con semilla registrada, sin estratificar por etiquetas. Los baselines y convencionales se comparan sobre esas mismas claves usando sus OOF originales. La métrica del panel es exploratoria y se conserva separada del benchmark completo y de la utilidad semanal.

## Resultado verificado el 26 de noviembre de 2026

Se completaron los tres folds de TabPFN y el panel generativo en la misma fase, con el snapshot, las ocho variables y las particiones congeladas. MLflow exportó **40 corridas únicas, 33 `FINISHED` y 7 `FAILED`**. Las siete nuevas son el run de SmolLM2, el padre y el fold fallido del ensayo con lotes de 64, y el padre y los tres folds terminados con lotes de 512. La auditoría cotejó en la API las 33 corridas anteriores, sus 812 métricas, estados, padres y SHA. Los dos commits del PSet #4 previos a esta fase siguen en el historial y el registro sigue sin versiones ni aliases. [CSV exportado](corridas.csv) · [Conservación de la Fase 3.2](evidencia/fase_3_3/conservacion-fase-3-2.json) · [Verificación final](evidencia/fase_3_3/verificacion-final.json) · [Notebook 03 ejecutado](../notebooks/03_baseline_candidatos.ipynb).

El prompting y el primer intento de TabPFN se ejecutaron desde `45101b103279e903589a0662de7a40402e62f9c5`. El benchmark fundacional completo se ejecutó desde `dae331943fac68b024a91103a08b61e437fe6beb`. Los hashes de configuración se cotejan con el archivo versionado en cada commit. El cierre documental y el notebook con salidas quedaron como cambios locales posteriores. [Primer SHA](evidencia/fase_3_3/git-inicial.json) · [SHA del benchmark completo](evidencia/fase_3_3/git.json) · [Versiones y hashes](evidencia/fase_3_3/versiones-y-alcance.json).

### Benchmark completo de TabPFN

| Fold | Train / validación | ROC-AUC | AP | Inferencia (s) | Pico RSS |
|---|---:|---:|---:|---:|---:|
| 2021 | 3.513 / 2.000 | 0,567485 | 0,610031 | 141,60 | 665,0 MiB |
| 2022 | 5.487 / 2.000 | 0,567244 | 0,637236 | 268,41 | 745,0 MiB |
| 2023 | 7.514 / 1.510 | 0,567102 | 0,630994 | 353,43 | 796,7 MiB |
| **Media ± DE** | **5.510 OOF** | **0,567277 ± 0,000194** | **0,626087 ± 0,014251** | — | — |

Las 5.510 claves y sus etiquetas fueron contrastadas contra el snapshot y los folds históricos. Los tres folds se completaron en CPU. La inferencia sumó 763,45 s en total y la media simple por fold fue 146,36 ms por fila. El mínimo de RAM disponible mientras corría TabPFN fue 6,71 GiB. Se conservaron seis `DeprecationWarning` por fold y los estados y recursos de cada proceso. El intento de 64 se detuvo por latencia proyectada, con 192 predicciones procesadas y sin calcular métricas. MLflow conserva sus dos estados fallidos y el recibo explica la detención deliberada. [Folds completos y métricas](evidencia/fase_3_3/tabpfn-adcaad58f6604cfbb9c8e385dbee5c17/folds-completos.csv) · [OOF de TabPFN](evidencia/fase_3_3/tabpfn-adcaad58f6604cfbb9c8e385dbee5c17/oof-tabpfn.csv) · [Detención del ensayo de 64](evidencia/fase_3_3/tabpfn-85b5296934764f77a9998b88d3c92095/2021/detencion-planificada.json).

En el benchmark completo, logística ocupó el primer lugar por ROC-AUC media (0,570464 ± 0,002261), seguida de TabPFN (0,567277 ± 0,000194) y SVC (0,554149 ± 0,015608). TabPFN tuvo la menor desviación AUC de los modelos con scores variables dentro de cada fold. La diferencia de 0,00319 frente a logística y la estabilidad observada describen tres cortes expansivos correlacionados. La comparación completa conserva los cinco convencionales, las dos líneas base y TabPFN. [Tabla completa](evidencia/fase_3_3/tabpfn-adcaad58f6604cfbb9c8e385dbee5c17/comparacion-completa.csv).

| Cupo semanal | Costo regla académica | Costo TabPFN | Reducción de TabPFN | Piso ideal | Reducción máxima |
|---|---:|---:|---:|---:|---:|
| 5 % | 1,64537 | 1,63521 | 0,62 % | 1,58439 | 3,71 % |
| **10 % principal** | **1,57495** | **1,56189** | **0,83 %** | **1,42976** | **9,22 %** |
| 20 % | 1,44737 | 1,40672 | 2,81 % | 1,12214 | 22,47 % |

Al cupo principal, TabPFN recomendó 482 casos, con 300 TP, 182 FP y 2.808 FN. Logística conservó la mayor reducción observada al mismo cupo, 1,01 %. Permanecen idénticos el costo de todas las estrategias anteriores, los casos elegibles y el diagnóstico de imposibilidad matemática del 10 % en estas ventanas. La comparación es OOF y utiliza clases sintéticas. [Utilidad completa](evidencia/fase_3_3/tabpfn-adcaad58f6604cfbb9c8e385dbee5c17/utilidad-completa.csv) · [Utilidad por semana](evidencia/fase_3_3/tabpfn-adcaad58f6604cfbb9c8e385dbee5c17/utilidad-semanal.csv).

### Recomendación para el tuning posterior

- **Logística** por su primer lugar técnico, AUC estable, costo más bajo al cupo principal y baja latencia.
- **SVC** por la segunda AUC entre las familias convencionales y la reducción de 0,69 % en el cupo principal. Sus márgenes sirven para ordenar y cualquier calibración futura debe validarse por tiempo.
- **HistGradientBoosting** por elegibilidad para regularización y tercer lugar convencional por ROC-AUC. Tiene una brecha de AUC de 0,34145 y costo ligeramente mayor al de la regla al cupo principal. Su ajuste se deberá juzgar frente a esas dos deficiencias.

TabPFN queda como referencia fundacional completa. Un presupuesto de 30 configuraciones al tiempo CPU observado demandaría más de seis horas solo de inferencia. SmolLM2 queda como evidencia de prompting sobre panel. La recomendación usa el benchmark completo y el protocolo predeclarado. Esta fase termina antes de tuning, evaluación independiente o promoción. Se preservan el hold-out de 2024, Snowflake y los PSets históricos.

## Prompting auténtico · panel temporal de 120 claves

SmolLM2 produjo **150 respuestas válidas**, 30 en el ensayo de entrenamiento y 120 en el panel de validación. Las 150 pasaron en el primer intento, sin reintentos, errores de transporte ni sustitución de respuestas. El ensayo registró p50 de 1,392 s y p95 de 4,929 s. La proyección a partir del p95 fue de 7,54 h para 5.510 casos y activó el panel predeclarado de 40 por fold. En el panel la latencia p50 fue de 1,302 s y el p95 de 1,514 s. El servidor llegó a 558,7 MiB de RSS y el host mantuvo al menos 6,56 GiB libres durante este proceso. Se preservan los audit logs y se comprobó que el servidor quedó cerrado al terminar. [Ensayo](evidencia/fase_3_3/llm-6c30166e85f445ea84affd77eaab6a18/ensayo.json) · [Recursos](evidencia/fase_3_3/llm-6c30166e85f445ea84affd77eaab6a18/recursos.json).

| Candidato en panel | ROC-AUC media ± DE | AP media |
|---|---:|---:|
| HistGradientBoosting | 0,64990 ± 0,01709 | 0,70551 |
| Logística | 0,59391 ± 0,04830 | 0,64801 |
| SVC | 0,56459 ± 0,03746 | 0,62923 |
| Random forest | 0,55950 ± 0,05030 | 0,60679 |
| Regla académica | 0,53441 ± 0,04199 | 0,61085 |
| MLP | 0,50501 ± 0,02667 | 0,61845 |
| Dummy prior | 0,50000 ± 0,00000 | 0,51667 |
| SmolLM2‑360M | **0,39652 ± 0,03762** | **0,50432** |

En 2021, 2022 y 2023 SmolLM2 obtuvo ROC-AUC de 0,43985, 0,37218 y 0,37752, con cuatro, tres y cinco valores de score distintos. El experimento acredita que se ejecutó prompting generativo con este modelo y configuración. Su ranking quedó por debajo del Dummy y se conserva con la orientación de clase predeclarada. La prevalencia del panel fue 62/120. Se verificaron las ocho características y ejemplos de train, las mismas 40 claves por fold para los ocho métodos y las 24 combinaciones modelo–fold de AUC y AP. El panel contiene 93 semanas con claves y como máximo tres casos por semana y fold. Aplicar literalmente los cupos del 5 %, 10 % y 20 % da cero contactos en los tres casos, por lo que la utilidad por cupo se interpreta únicamente en el benchmark completo. [Prompts y respuestas reales](evidencia/fase_3_3/llm-6c30166e85f445ea84affd77eaab6a18/inferencias.jsonl) · [Predicciones por clave](evidencia/fase_3_3/llm-6c30166e85f445ea84affd77eaab6a18/panel-scores-comunes.csv) · [Validación](evidencia/fase_3_3/verificacion-llm.json).

## Capturas para el paquete documental

1. En MLflow, el experimento `pset4_predial_urbano` con el filtro `tags.fase = 'fase_3_3'`, columnas de estado, nombre, padre y SHA. Incluir los intentos fallidos y el hijo de cada fold.
2. En el run de TabPFN, la configuración CPU, modo `low_memory`, tamaño de lote, hash del checkpoint, métricas y recursos. Incluir el fold 2023 con las 7.514 filas de entrenamiento.
3. En el run del LLM, el ensayo de 30 casos, la cobertura del panel y un ejemplo sintético del prompt y su respuesta JSON real. Mantener las métricas del panel visibles con su denominador.
4. En el notebook 03, una captura de cada tabla. La primera muestra el benchmark completo y la segunda, el panel de 120 claves. Incluir también el diagnóstico OOF del cupo principal en desarrollo.
5. En Snowsight, recuperar del historial el Query ID del snapshot original y su linaje, evitando capturar credenciales. En Git, mostrar `git log --oneline -4` con los commits históricos y los de la fase.
