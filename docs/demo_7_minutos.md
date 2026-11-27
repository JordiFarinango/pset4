# Demostración final · 6:55

Abrir las pestañas antes de grabar. Entrar al Kestra aislado en ventana privada y cargar la credencial desde `.runtime/fase_4_7a/kestra.env` fuera de cámara. Usar los contenedores activos y los recibos guardados. El video termina a **6:55**.

| Tiempo | Pantalla y acción | Narración |
|---|---|---|
| 0:00–0:35 | Abrir [arquitectura](arquitectura.png) y ejecutar los comandos de salud de abajo. | «La plataforma académica integra Snowflake, dbt, Spark, Kestra, MLflow, FastAPI y Streamlit. Los servicios están activos. El arranque integral con volúmenes vacíos queda pendiente por RAM». |
| 0:35–1:25 | Abrir [Kestra original, carga 2019](http://127.0.0.1:8085/ui/main/executions/pset4.sintetico/ingesta/3CNwWBBbl7qeKB0TrEVklg). Mostrar el grafo, el recibo dbt y las capturas de retry y backfill del memo, anexo A. | «La OBT original reúne 12.000 obligaciones y 20 columnas. La conciliación incluye 18.988 movimientos. El retry y el backfill recuperaron las ventanas sin duplicarlas». |
| 1:25–2:05 | Mostrar [MLflow original](http://127.0.0.1:5004), el [informe experimental](fase_3_5.md) y los recibos 200/422, rollback y fallback en el anexo A. | «Logística v1 sirve predicciones. El cambio técnico v1 → v2 → v1 verificó recarga y respaldo. TabPFN se evaluó en tres folds con panel fijo y tuning incompleto». |
| 2:05–2:50 | Abrir [tablero original](http://127.0.0.1:8501), seleccionar el lote 08 y mostrar el [ciclo original](fase_4_4.md). | «El lote 08 mostró deriva. El ajuste original se abrió por calendario y el challenger v3 se rechazó porque encarecía la revisión y falló la no inferioridad. El original conserva v1/v3». |
| 2:50–3:55 | Abrir [v02 aislado](http://127.0.0.1:18087/ui/main/executions/pset4.aislado47a/monitoreo/2qGKqITybpKrvcZeVzRlwC) y su [disparo original](http://127.0.0.1:18087/ui/main/executions/pset4.aislado47a/reentrenamiento/6YntLRGUA8o9rGaTZK5vWF). Mostrar captura 69 y el ledger. | «Los lotes v01 y v02 tenían 800 etiquetas maduras cada uno. Ambos confirmaron pérdida de AUC y brecha de costo. El segundo disparó automáticamente un ajuste. Se corrigió el traspaso de la alerta y se recuperó la ejecución con el mismo linaje». |
| 3:55–5:00 | Mostrar captura 70, la [ejecución aislada final](http://127.0.0.1:18087/ui/main/executions/pset4.aislado47a/reentrenamiento/7UAz2XzIigL2QbkD0jtWnR) y el [recibo de comparación](evidencia/fase_4_7a/reentrenamiento-comparar.json). | «En 650 casos independientes el costo pasó de 1,314 a 1,178 y el AUC de 0,429 a 0,701. El Brier empeoró de 0,279 a 0,319. La aprobación humana quedó registrada. Se recuperó solo la decisión tras el HTTP 409». |
| 5:00–5:50 | Abrir [MLflow aislado](http://127.0.0.1:15047/#/experiments/1/runs/d3b0c0a4f4a34150b68bc32101a09018). Ejecutar la comparación de aliases y la predicción aislada de abajo. | «El champion aislado ahora es v2. El ID de imagen, el del contenedor y la hora de inicio coincidieron antes y después. La API recargó el alias y puntuó sin persistir una nueva fila». |
| 5:50–6:55 | Mostrar [CI](https://github.com/JordiFarinango/pset4/actions/workflows/ci.yml), [CD](https://github.com/JordiFarinango/pset4/actions/workflows/cd.yml), [GHCR](https://github.com/JordiFarinango/pset4/pkgs/container/pset4%2Fapi), y la [matriz](matriz_cumplimiento.md). | «El escenario original ahorró 2,71 % frente a la regla. El aislado ahorró 10,3 % frente al champion y 5,4 % frente a la regla. Recomendamos ajustar y revisar calibración y cobertura antes de escalar. El siguiente entregable es el enlace del video». |

## Comandos de PowerShell desde pset_4

La primera consulta de Docker usa la configuración local ya autorizada. La comparación de aliases es de lectura. La predicción usa la API aislada con persistencia deshabilitada.

```powershell
$env:DOCKER_CONFIG = (Resolve-Path .runtime/docker-client).Path
docker ps --filter 'name=pset4-' --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
$original = Invoke-RestMethod 'http://127.0.0.1:8001/modelo'
$aislado = Invoke-RestMethod 'http://127.0.0.1:18047/modelo'
$original, $aislado | Select-Object alias, version, run_id
Invoke-RestMethod 'http://127.0.0.1:18047/salud'
$muestra = (Get-Content tests/fixtures/fase_4_1/muestra.json -Raw | ConvertFrom-Json)[0]
Invoke-RestMethod 'http://127.0.0.1:18047/predecir' -Method Post `
  -Headers @{'Idempotency-Key' = [guid]::NewGuid().ToString()} `
  -ContentType 'application/json' -Body ($muestra | ConvertTo-Json -Compress) |
  Select-Object prediccion_id, probabilidad, version, run_id, operacion_real_habilitada
git rev-parse HEAD
```

Mantener abiertos ambos entornos. Para rollback, fallback, reintentos y pausas, mostrar los recibos y capturas. Las decisiones y aliases quedan como en la evidencia. Incorporar al memo el enlace cuando exista la grabación.
