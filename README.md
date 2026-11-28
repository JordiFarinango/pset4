# PSet #4 · Priorización de revisión predial

Prototipo académico con datos sintéticos. Estima al emitir si una obligación conserva saldo al día 90, con etiqueta disponible al día 91. La operación propuesta es batch diario y revisión humana semanal al cupo del 10 %. El servicio individual usa umbral 0,54. Los costos FP=1 y FN=3 son supuestos académicos y las acciones municipales siguen deshabilitadas.

La simulación redujo el costo agregado 2,71 % frente a la regla y 8,89 % frente a no actuar. La meta del 10 % quedó sin alcanzar. MLflow conserva logística v1 como champion, SVC v2 como versión histórica y logística reajustada v3 como challenger rechazado. [Auditoría](docs/fase_4_5.md) · [Matriz de cumplimiento](docs/matriz_cumplimiento.md).

## Arranque

1. Usar Docker Engine Linux o Docker Desktop, Compose v2 con soporte de `env_file.format`, y Python 3.12. Reservar 5 GiB libres en el host antes de disparar procesos pesados y usar un trabajo a la vez.
2. Crear un entorno local y ejecutar `python -m pip install -r requirements.txt`. Streamlit y dbt usan sus dependencias separadas en las imágenes. Copiar `.env.example` a `.env` con las rutas de operación. Los archivos `postgres.env`, `kestra.env`, la frase de clave y la clave privada viven fuera del repositorio. [Preparación de la cuenta y secretos](docs/operacion.md#configuración-y-arranque).
3. En el **host existente**, ejecutar desde la raíz **`python -m infra.arrancar`**. Usa el único manifiesto `docker-compose.yml` y conserva los cinco proyectos de Compose ya instalados, sus contenedores, redes, puertos y volúmenes. `python -m infra.arrancar --validar` valida los perfiles antes de arrancar.
4. Para un **proyecto limpio**, preparar las imágenes y las entradas antes de activar todos los servicios. En una instalación nueva, ejecutar `docker compose --profile plataforma build SERVICIO` una vez por servicio, en orden `bridge`, `spark`, `api` y `tablero`. Preparar las carpetas locales del cuadro de abajo. Después se levantan todos los servicios con **`docker compose --profile plataforma up -d --no-build --wait`**. Antes de iniciar la infraestructura auxiliar en un proyecto limpio, se pueden iniciar solo las cuatro bases con `docker compose up -d --wait` y el tracking con `docker compose --profile tracking up -d --wait mlflow`. Poner un proyecto limpio en otro host o usar una identificación de proyecto y puertos libres si convive con el actual.

| Entrada | Procedencia |
|---|---|
| `.runtime/fase_4_1/control/` | Crear directorio vacío para el interruptor manual. La variable `PSET4_PERSISTIR_SNOWFLAKE` abre el registro de nuevas predicciones académicas. |
| `.runtime/fase_4_2/publico/` | Generada por `python -m infra.generar42` al iniciar una nueva simulación autorizada. La custodia vive en otra carpeta y queda fuera de la imagen. |
| `.runtime/fase_4_3/` | `python -m monitoreo.preparar` tras existir la referencia de desarrollo y los recibos de producción. |
| `.runtime/fase_4_4/` | `python -m infra.generar44` en una instancia nueva, con manifiesto y custodia. Fijar `PSET4_REENTRENO_GIT_SHA` al commit limpio de ajuste. |

La API y el tablero solo se publican en loopback. Puertos predeterminados 8000, 8501, 8085 (Kestra) y 5004 (MLflow). El host actual conserva la API en 8001. El arranque completo desde volúmenes vacíos queda pendiente por RAM. Las etiquetas verificables por SHA se publican en [GHCR](https://github.com/JordiFarinango/pset4/pkgs/container/pset4%2Fapi) tras [CI](https://github.com/JordiFarinango/pset4/actions/workflows/ci.yml) y [CD](https://github.com/JordiFarinango/pset4/actions/workflows/cd.yml).

Cuando CD publique la imagen, fijar `PSET4_API_IMAGE=ghcr.io/jordifarinango/pset4/api:SHA_DE_CI` en el entorno o en `.env`. Desde el entorno de destino, ejecutar `docker compose --profile plataforma pull api` y `docker compose --profile plataforma up -d --no-build --pull never --wait` con las demás imágenes ya preparadas. La API y los tres workers comparten la etiqueta. Validar el SHA del paquete publicado antes de aplicarlo a un despliegue existente. [Docker Compose pull](https://docs.docker.com/reference/cli/docker/compose/pull/) · [Docker Compose up](https://docs.docker.com/reference/cli/docker/compose/up/).

## Orden de reproducción

Todos los comandos parten de la raíz. Mantener cerradas las escrituras de ingesta en la cuenta académica existente. Para publicar de nuevo, preparar otro destino expresamente autorizado con los scripts de la fase correspondiente.

| Orden | Procedimiento y criterio |
|---|---|
| Fuente → RAW | Verificar `data/synthetic_v1/` con `python -B -m tests.acceptance`. Validar/importar `kestra/ingesta.yml` con `python -B -m infra.operar flujo validar` y `flujo crear`. Ejecutar `validar` por cohorte antes de abrir escrituras. El modo `reconciliar` verifica publicaciones existentes con gate cerrado. |
| Bronze → Silver → Gold → OBT | `ingesta.yml` ejecuta dbt y Spark en modo `cargar` sobre el destino preparado. Habilitar solo las cohortes acordadas. Para un ensayo aislado, preparar `snowflake/fase_4_5_aislado.sql` y ejecutar `python -m infra.aislado45` en un proyecto de auditoría nuevo. Relee RAW sintético, construye las vistas en una base apartada y deja la OBT regenerada en el volumen de prueba. |
| OBT → EDA → modelo | `python -m infra.extraer_obt` documenta las opciones de extracción con `--help`. La Fase 3.1 conserva el snapshot autenticado. Seguir las fases 3.2–3.5 para ejecutar referencia, candidatos, tuning y evaluación en una instancia nueva. Para reproducir el informe existente, ejecutar los notebooks sobre sus recibos aprobados sin repetir entrenamientos. |
| Registro → API | La Fase 3.5 registra las versiones iniciales y comprueba el alias. La Fase 4.1 exporta el modelo offline para pytest. Verificar `GET /salud`, `GET /modelo` y `POST /predecir`, con `Idempotency-Key` UUID. [Ejemplos y recibos](docs/fase_4_1.md). |
| Simulación | Después de preparar el esquema de Fase 4.2, cargar emisiones, desplegar `produccion_lotes.yml` con `infra.operar42`, puntuar y sellar el cupo. Abrir etiquetas en su corte y exportar. [Secuencia verificada](docs/fase_4_2.md). |
| Monitoreo | Preparar el esquema con el SQL de Fase 4.3, congelar la referencia y desplegar `monitoreo.yml`. Ejecutar una vez que estén maduras las etiquetas. Consultar el tablero y exportar los CSV. [Política y pruebas](docs/fase_4_3.md). |
| Reentrenamiento | Preparar el esquema de Fase 4.4, generar 2028–2029 con el protocolo congelado y desplegar `reentrenamiento.yml`. Verificar el disparador antes de ajustar. La pausa registra la decisión humana y la API conserva v1 en el ciclo verificado. [Resultados y recuperación de la decisión](docs/fase_4_4.md). |

`python -m infra.ejecutar_notebooks --todos` ejecuta los siete notebooks con kernels nuevos y los recibos sintéticos mínimos que acompañan la entrega. La salida guardada también permite revisarlos directamente. Los archivos de estado, las credenciales, la clave de custodia, los volúmenes y los modelos descargados quedan fuera de Git.

Para repetir el diagnóstico contra la lectura real de Snowflake de la Fase 2.4, usar `python -B -m tests.diagnosticar_calidad` con los recibos del [paquete académico de verificación](docs/fase_2_5.md).

## Video de demostración

[Video de demostración del PSet #4](https://youtu.be/9lrpJTnBM4g).

## Pruebas y entrega

### Reentrenamiento verificado en dos escenarios

El entorno original ajustó por calendario. En el hold-out de 400 obligaciones, v3 elevó el costo de 1,885 a 1,905. La revisión humana rechazó la promoción y el registro conserva `champion=v1` y `challenger=v3`. [Escenario original](docs/fase_4_4.md).

El ensayo 4.7A aisló Kestra, MLflow, el ledger Snowflake y la API. Dos lotes maduros activaron un único ajuste por desempeño. En 650 casos independientes, el costo pasó de 1,314 a 1,178 por obligación (−10,3 % frente a v1) y el ROC-AUC de 0,429 a 0,701. El Brier empeoró de 0,279 a 0,319. Se recuperaron el fallo inicial al pasar la alerta y el HTTP 409 del registro de la aprobación. La aprobación quedó persistida, la API aislada cargó v2 con el mismo contenedor e imagen y el entorno original conservó sus aliases. [Informe 4.7A](docs/fase_4_7a.md) · [CSV del ensayo aislado](docs/exportaciones/fase_4_7a/).

El perfil aislado expone Kestra en 18087, MLflow en 15047 y la API en 18047 en loopback. TabPFN se evaluó en tres folds del benchmark y el tuning del panel acotado quedó incompleto. Este ensayo sintético tampoco acredita la meta de 10 % frente a la regla ni desempeño municipal.

```sh
python -m pytest -q
python -m pip check
python -B -m tests.acceptance
```

- [Arquitectura](docs/arquitectura.png) · [Modelo dimensional](docs/modelo_dimensional.png) · [Contrato](docs/contrato_datos.md).
- [Cambios de PSets #1–#3](docs/cambios.md) · [Historial](docs/historial/) · [Evidencia académica](docs/evidencias.md).
- [Documento técnico](docs/PSet4_memo_Farinango_Andrango.pdf) · [Presentación](docs/PSet4_presentacion_Farinango_Andrango.pdf).
- [413 corridas](docs/corridas.csv) y [dos reentrenamientos](docs/reentrenamientos.csv), con la columna `entorno` para separar el Registry original y el aislado.
- [Predicciones](docs/predicciones.csv) · [Monitoreo](docs/monitoreo.csv) · [Alertas](docs/alertas.csv) · [Exportaciones aisladas](docs/exportaciones/fase_4_7a/).
- [Reserva sintética de emisiones](docs/evidencia/fase_3_5/emision-reservada.parquet) y [manifiesto de huellas](docs/evidencia/fase_3_5/manifiesto-reserva.json). El Parquet contiene las claves y características disponibles al emitir, sin etiquetas ni movimientos, para verificar la independencia de las poblaciones posteriores.
