# Fase 3.2 · Versionado, MLflow y comparación inicial

La comparación utiliza el snapshot autenticado de `PSET4_SINTETICO.OBT.OBT_PREDIAL`, consulta `01c8ae12-030a-1f57-0013-16ae000bb336`. Se revalida la huella, el linaje de las seis cohortes, la paridad de las 20 columnas, las ocho features y las posiciones de las particiones. La CV opera en 9.510 casos elegibles y contempla 5.510 predicciones OOF por candidato, distribuidas en los folds de 2021 a 2023. El hold-out 2024 se mantiene como evidencia del PSet #3.

La corrección visual del cuarto hallazgo imprime una frase y preserva su contenido estadístico. La evidencia de la Fase 3.1 permanece separada de las nuevas ejecuciones. Las capturas de la ingesta se incluyen en el anexo A del [memo técnico](PSet4_memo_Farinango_Andrango.pdf).

## Resultado verificado el 26 de noviembre de 2026

**21 folds completos**, 7 agregadores y **38.570 predicciones OOF** sobre 5.510 obligaciones por candidato. El CSV consultado a la API contiene **28 runs `FINISHED` y 5 `FAILED`**. El SHA de los 28 runs completos es `38dfa2b134732ae84f2cee5096055e5b5a7ae067`. Los cinco fallos iniciales conservan `63cb62e4411d18034687d31645df086144b83ccf`. La verificación posterior al ajuste encontró el árbol limpio y comprobó las firmas y ejemplos de los 21 modelos registrados como artefactos. El registro independiente quedó sin versiones ni aliases. [CSV de MLflow](corridas.csv) · [Notebook ejecutado](../notebooks/03_baseline_candidatos.ipynb).

| Candidato | ROC-AUC train | ROC-AUC CV ± DE | AP CV | Brecha AUC | Ajuste medio (s) | Inferencia media (ms/fila) |
|---|---:|---:|---:|---:|---:|---:|
| Logística | 0,57507 | **0,57046 ± 0,00226** | 0,62876 | 0,00461 | 0,063 | 0,030 |
| SVC | 0,65729 | 0,55415 ± 0,01561 | 0,60957 | 0,10314 | 1,564 | 0,970 |
| HistGradientBoosting | 0,88381 | 0,54236 ± 0,02086 | 0,60119 | 0,34145 | 0,276 | 0,034 |
| MLP | 0,71238 | 0,53445 ± 0,01380 | 0,59559 | 0,17793 | 2,814 | 0,030 |
| Random forest | 1,00000 | 0,51868 ± 0,00738 | 0,57898 | 0,48132 | 0,716 | 0,054 |
| Regla académica | 0,52219 | 0,51838 ± 0,02691 | 0,58406 | 0,00381 | 0,058 | 0,031 |
| Dummy prior | 0,50000 | 0,50000 ± 0,00000 | 0,56440 | 0,00000 | 0,057 | 0,025 |

La logística lideró el ranking técnico provisional. Random forest obtuvo AUC 1,00 en train y una brecha de 0,48132. HistGradientBoosting también mostró una brecha amplia. MLP llegó a su límite predeterminado de 200 iteraciones sin converger en los tres folds. Los 21 ajustes conservaron el aviso de inferencia de firma sobre el campo entero. El plazo de emisión es no nulo en el contrato y en el snapshot. Se mantuvieron los márgenes de SVC como scores de ordenamiento. La tabla completa incluye medias, desviaciones estándar muestrales y métricas de entrenamiento y validación. [Resumen completo](evidencia/fase_3_2/cv-20261127T010417891562Z/comparacion.csv).

### Utilidad bajo cupo

Se evaluaron las mismas 5.510 claves OOF, con 3.108 positivas. La columna de mejora observada compara el modelo con menor costo y la regla académica al mismo cupo. El piso ideal se calcula semana a semana y usa etiquetas retrospectivas solo para mostrar el límite matemático.

| Cupo semanal | Contactos máximos | Costo regla | Piso ideal | Reducción máxima | ¿Posible la meta del 10 %? | Mejor modelo observado | Reducción observada |
|---|---:|---:|---:|---:|---|---|---:|
| 5 % | 198 | 1,64537 | 1,58439 | 3,71 % | No | HistGradientBoosting | 0,79 % |
| **10 % principal** | **482** | **1,57495** | **1,42976** | **9,22 %** | **No** | Logística | **1,01 %** |
| 20 % | 1.047 | 1,44737 | 1,12214 | 22,47 % | Sí | Logística | 2,96 % |

Al 10 %, logística redujo el costo a 1,55898 y obtuvo 304 aciertos, 178 FP y 2.804 FN. La política por importe costó 1,57568 y la opción sin recordatorios 1,69220. Con 5 % o 10 %, ni una política con predicciones perfectas alcanzaría la meta en estas ventanas. Con 20 % la meta es viable en teoría y los candidatos quedaron por debajo de ella. Se conserva como principal el cupo del 10 % fijado antes de puntuar. Estos resultados OOF describen la comparación exploratoria sobre datos sintéticos. [Utilidad agregada](evidencia/fase_3_2/cv-20261127T010417891562Z/utilidad.csv).

### Recursos, incidencias y revisiones locales

- La primera lectura de memoria disponible mostró 2,94 GiB y se pospusieron los ajustes. La primera ejecución del preflight también requirió convertir la ruta del disco a texto para `psutil` en Windows. El reintento guardó 5,79 GiB disponibles, 6 núcleos físicos, 12 hilos, 4.096 MiB de VRAM de los que 3.753 estaban libres, y los cinco servicios saludables. Durante los ajustes completos el mínimo de RAM disponible fue 6,00 GiB y el máximo RSS del árbol de un worker fue 477,2 MiB. Kestra alcanzó 81,61 % como máximo entre los preflights guardados. [Evidencia académica](evidencias.md).
- El smoke de MLflow guardó su primera corrida, pero la consola de Windows no pudo imprimir los caracteres de la URL de tracking. Modo UTF-8 permitió recuperar el mismo ID `020183f6fda14b87a5db51702c92ea16` y verificarlo después del reinicio del servicio aislado. [Prueba de persistencia](evidencia/fase_3_2/mlflow.json).
- Los tres folds Dummy del primer commit completaron el cálculo local y fallaron al registrar el artefacto. Se conservaron como `FAILED`, junto con los padres Dummy y regla académica del lote interrumpido. El intento corregido usa la lista de tipos comprobados de cada pipeline propio. [Evidencia académica](evidencias.md).
- El primer commit incluyó 112 blobs cotejados byte a byte con la auditoría. La corrección del serializador pasó la auditoría de nuevo y se guardó en un segundo commit local. El notebook ejecutado y el cierre documental quedaron como cambios posteriores al SHA usado en los fits. `origin` permanece configurado y no hubo `push`. [Evidencia académica](evidencias.md).
- El cuarto hallazgo de EDA se reejecutó con un kernel limpio y se comparó con el JSON original. La frase coincidió y los demás datos quedaron idénticos. El notebook de features, los recibos originales y el snapshot de Snowflake se conservaron. [Consolidación de la Fase 3.1](evidencia/fase_3_2/consolidacion-3-1.json).

## Versionado y prueba de infraestructura

El proyecto raíz `pset_4` tiene Git independiente, rama `main` y `origin` en `https://github.com/JordiFarinango/pset4.git`. Antes de entrenar, `infra/auditar_git.py` inspecciona el inventario de archivos elegibles, configuraciones, JSON, notebooks con salidas y formatos de credenciales. Los Parquet aprobados se verifican por huella y corresponderán a la población sintética. Los ZIP históricos se inventarían y se conservan fuera del índice. Solamente se incluyen artefactos revisados de la Fase 3.1. Las evidencias históricas pendientes de selección, las salidas nuevas, secretos, entornos, DB, modelos y caches permanecen en rutas excluidas. La auditoría requiere revisar cualquier alerta antes de crear el commit. El ejecutor exige que `HEAD` sea un commit auténtico con checkout limpio y que la extracción de Snowflake esté versionada. MLflow recibe el SHA, el digest del árbol de código y las huellas analíticas. La publicación remota queda para una decisión posterior del usuario.

MLflow 3.18.0 se ejecuta desde `docker-compose.mlflow.yml` con imagen fijada por digest, healthcheck, un worker y puerto `127.0.0.1:5004`. El Compose tiene proyecto `pset4-tracking`. SQLite y artefactos usan volúmenes exclusivos. `pset4_predial_urbano` recibe las corridas académicas. `pset4_infra_smoke` verifica conectividad y preservación del mismo artefacto al reiniciar únicamente el nuevo MLflow. El registro `pset4-predial-urbano-modelo` queda preparado para fases posteriores. [Documentación de tracking de MLflow](https://mlflow.org/docs/latest/self-hosting/architecture/tracking-server/).

## Comparación predeclarada

Dummy prior y regla de negocio se comparan con logística, RF, HistGradientBoosting, MLP y SVC. Los constructores convencionales conservan los defaults de scikit-learn 1.7.2. La única excepción, donde el parámetro existe, es `random_state` con semillas 20261117–20261119. SVC mantiene `probability=False` y usa el margen para AUC y AP, y su decisión nativa para las métricas de clase. La regla de negocio conserva la sigmoide de importe estandarizado y seno del mes, umbral 0,50. La política por importe se evalúa como política operativa sobre las mismas emisiones OOF. Los siete candidatos usan el mismo preprocesamiento del train del fold, con salida densa para los estimadores que la requieren.

El supervisor exige al menos 5 GiB disponibles, 10 GiB de disco y servicios saludables antes de cada ajuste. Ejecuta un worker y dos hilos nativos. Mide el árbol del worker, reserva 2,5 GiB al host y detiene el worker propio si supera 3 GiB de memoria o su tiempo máximo. Revisa salud y presión de Docker mientras corre. Un preflight que no pasa impide disparar un fit. Los intentos, fallos y advertencias se conservan.

El registro de los primeros modelos falló porque `skops` solicitó validar tipos del pipeline, incluido `FeatureGuard`. Se conservan los intentos iniciales por SHA y se corrige el registro para auditar los tipos detectados en el artefacto propio recién ajustado. Se limita la lista al código versionado del proyecto y a las dependencias fijadas y se guarda la lista en MLflow.

El cupo primario es **10 % semanal**, con sensibilidad **5 % y 20 %**. La semana comienza el lunes UTC, se limita por fold y se usa `floor(n × porcentaje / 100)`. Los empates se resuelven por el hash de la clave. El costo es `(FP + 3 × FN) / N`. El piso teórico selecciona a lo sumo `K` positivos de cada semana con conocimiento retrospectivo de la etiqueta, con `FP=0`. La meta del 10 % es alcanzable si ese piso es ≤0,90 del costo de la regla académica al mismo cupo. El cálculo es un diagnóstico de factibilidad, sin inferir efecto causal ni capacidad municipal. El ranking técnico y la comparación OOF serán preliminares hasta completar TabPFN, prompting y una evaluación independiente.

## Recursos para TabPFN y prompting futuro

El checkpoint histórico `tabpfn-v2-classifier-finetuned-zk73skhh.ckpt` pesa 29.009.539 bytes y tiene SHA-256 `cf8c519c01eaf1613ee91239006d57b1c806ff5f23ac1aeb1315ba1015210e49`. El intento histórico usó TabPFN 10.2.0 y Torch 2.15.0 en CPU, un estimador y `fit_with_cache`. Un fold de 3.513/2.000 terminó con 37,2 s de ajuste y el siguiente agotó el margen de memoria con 5.487 filas de train. El soporte no se deduce del tamaño del archivo. Los pesos V2 usan Prior Labs License 1.1 con atribución adicional. Verificar compatibilidad de los 7.514 registros del fold mayor, licencia, versión, SHA y memoria antes de reutilizar pesos. [Proyecto TabPFN](https://github.com/PriorLabs/TabPFN) · [Licencia de los pesos V2](https://huggingface.co/Prior-Labs/TabPFN-v2-clf/blob/main/LICENSE.txt).

El código de la instalación histórica declara hasta 10.000 ejemplos para V2 y aplica un límite predeterminado de 1.000 en CPU. En esa misma versión del paquete las variantes V3 tienen un límite predeterminado de 5.000 en CPU. `allow_cpu_large_dataset` existe como excepción y sus efectos deben evaluarse bajo un presupuesto medido. Para V2, usar GPU en laboratorio evita basar el ensayo principal en esa excepción local.

Para completar los tres folds, priorizar un host de laboratorio autorizado, con un presupuesto inicial de ≥16 GiB RAM libres o GPU compatible con ≥8–12 GiB de VRAM como estimación previa a medir. Confirmar que la variante soporta el conjunto completo, probar `low_memory` cuando esté disponible, un worker, lotes de predicción de 64, medir RSS/VRAM y fijar presupuesto por fold según un ensayo de recursos con la cohorte de train completa. La GTX 1650 local tiene 4 GiB. El intento previo y la capacidad actual justifican priorizar el laboratorio. Una variante de pesos, dispositivo o modo de inferencia distinta constituye una configuración nueva y requiere los tres folds de nuevo. Los presupuestos son referencias para preflight, sin garantía de que todos los casos quepan.

Para prompting, proponer un instruct cuantizado de tamaño contenido, por ejemplo Qwen2.5 1.5B Instruct Q4_K_M con `llama.cpp`, solo después de autorización de descarga y de revisión de licencia. Medir primero 30–50 casos exclusivos de train. Presupuestar 4 GiB libres para el proceso local, dos hilos, contexto ≤2.048 tokens, salida de score en JSON y un reintento predeclarado. Proyectar tiempo con el p50 y el p95 medidos. Como escenario de capacidad, 1–5 s/caso implicaría 1,5–7,7 h para 5.510 casos, más el preflight y reintentos. Un panel reducido se predeclara y se compara con todos los modelos sobre idénticas claves. Si se considera un proveedor, se aprobarían por separado licencia, costo, retención y permisos. Esta fase solo realiza el estudio de viabilidad. [Ficha oficial de Qwen GGUF](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) · [Motor llama.cpp](https://github.com/ggml-org/llama.cpp).

## Ejecución local

Desde `pset_4`, instalar `requirements-experimentos.txt`, arrancar el Compose de tracking y verificar la salud. En Windows usar el Python de `.venv` en modo UTF-8. Una vez revisado el commit y con el motor Docker accesible, ejecutar `python -B -X utf8 -m infra.experimentar`. El comando exporta `docs/corridas.csv` directamente desde MLflow y conserva las salidas del lote en `docs/evidencia/fase_3_2/`. El notebook `03_baseline_candidatos.ipynb` lee esas salidas. El archivo `docs/corridas.csv` y las evidencias de resultados están excluidos durante la ejecución para mantener la identidad del commit.

Siguen pendientes el despliegue de `reconciliar`, el `dbt build` definitivo, la reproducción integral desde cero y la incorporación de capturas de las fases anteriores. TabPFN, prompting, tuning, promoción de aliases e inferencia sobre un nuevo hold-out pertenecen a otros hitos.
