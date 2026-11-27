# Operación y reproducción

La Fase 2.4 verificó la carga de las seis cohortes. Los comandos de escritura de esta guía se reservan para una reproducción autorizada. El inventario histórico corresponde a la instantánea del 25 de noviembre de 2026.

## Inventario académico histórico

| Contenedor | Memoria observada | Volumen persistente conocido |
|---|---:|---|
| `pset2-cayambe-kestra-1` | 3,174 GiB | `pset2-cayambe_kestra_data` |
| `pset2-cayambe-postgres-1` | 110 MiB | `pset2-cayambe_postgres_data` |
| `pset2-cayambe-spark-1` | 74 MiB | Ninguno nombrado en el Compose base |
| `pset3-ml-mlflow-1` | 2,029 GiB | `pset3-ml_mlflow_backend`, `pset3-ml_mlflow_artifacts` |
| `pset3-experimentos-mlflow-1` | 401 MiB | `pset3-experimentos_mlflow_backend`, `pset3-experimentos_mlflow_artifacts` |

La auditoría también vio volúmenes anónimos. Para comprobar los montajes actuales, usar el formato indicado, que omite el entorno del contenedor.

```sh
# Lectura de inventario, uso y montajes
docker ps -a --format '{{.Names}} {{.Status}} {{.Ports}}' --filter label=com.docker.compose.project=pset2-cayambe
docker ps -a --format '{{.Names}} {{.Status}} {{.Ports}}' --filter label=com.docker.compose.project=pset3-ml
docker ps -a --format '{{.Names}} {{.Status}} {{.Ports}}' --filter label=com.docker.compose.project=pset3-experimentos
docker stats --no-stream pset2-cayambe-kestra-1 pset2-cayambe-postgres-1 pset2-cayambe-spark-1 pset3-ml-mlflow-1 pset3-experimentos-mlflow-1
docker inspect --format '{{.Name}} {{range .Mounts}}{{.Type}} {{.Name}} {{.Destination}}; {{end}}' pset2-cayambe-kestra-1 pset2-cayambe-postgres-1 pset2-cayambe-spark-1 pset3-ml-mlflow-1 pset3-experimentos-mlflow-1
docker volume inspect --format '{{.Name}}' pset2-cayambe_kestra_data pset2-cayambe_postgres_data pset3-ml_mlflow_backend pset3-ml_mlflow_artifacts pset3-experimentos_mlflow_backend pset3-experimentos_mlflow_artifacts
```

Antes de detenerlos, corroborar en la UI de Kestra que no haya ingestas activas, en Spark que no queden jobs y en los dos MLflow que no haya experimentos en progreso. Tras autorizar la detención y comprobar nombres, mantener el orden de los comandos siguientes.

```sh
# Cambian estado. Conservan contenedores y todos sus volúmenes.
docker stop -t 120 pset2-cayambe-kestra-1
docker stop -t 60 pset2-cayambe-spark-1
docker stop -t 60 pset2-cayambe-postgres-1
docker stop -t 60 pset3-ml-mlflow-1 pset3-experimentos-mlflow-1
```

Luego repetir el inventario y el preflight. La recuperación posterior de esos servicios, si se autoriza, usa `docker start pset2-cayambe-postgres-1`, espera a que esté healthy y arranca sus dos dependientes con `docker start pset2-cayambe-kestra-1 pset2-cayambe-spark-1`. Para los dos MLflow usar `docker start pset3-ml-mlflow-1 pset3-experimentos-mlflow-1`. El servicio `actacayambe-sqlite-demo-web-1` queda fuera de la operación académica.

## Capacidad del nuevo proyecto

| Servicio nuevo | RAM máxima | CPU máxima |
|---|---:|---:|
| PostgreSQL | 256 MiB | 0,5 |
| Kestra | 1.400 MiB | 1,5 |
| Bridge Linux (incluye dbt) | 640 MiB | 1 |
| Spark local | 1.200 MiB | 2 |
| Suma de límites | 3.496 MiB, aproximadamente 3,41 GiB | 5 |

La auditoría registró 2,72 GiB libres en el host y 9,647 GiB visibles en Docker. La disponibilidad histórica del host está por debajo del nuevo umbral de 5 GiB. El script de preflight verifica memoria disponible, motor Linux con 4 GiB y 4 CPU visibles, 10 GiB de disco libre en el proyecto y puerto 8085 sin listener. Para Docker Desktop comprobar también memoria del host Windows con su monitor de recursos. Usar un host Linux con margen suficiente si el preflight no pasa.

En una prueba futura, tomar muestras cada 30 s con `docker stats --no-stream` y leer `MemAvailable` en el host. Suspender nuevos disparos ante OOM, pérdida de salud, menos de 1 GiB libre o más del 90 % del límite de memoria en dos muestras. Registrar estado, pausar el calendario y reconciliar el ledger si había promoción en curso. Con autorización de detención, `docker compose stop -t 60 kestra bridge spark postgres` afecta solo a este proyecto y conserva los volúmenes.

## Configuración y arranque

1. Usar Docker Engine Linux/Compose v2 y Python 3.12 para verificaciones locales. Preparar un directorio externo para secretos, con permisos limitados a sus servicios. El bridge uid 185 debe poder leer sus archivos en el montaje de solo lectura. Debe existir el directorio externo aunque se pruebe con el modo de validación, en cuyo caso puede estar vacío.
2. Fuera del repo, crear `postgres.env` con `POSTGRES_PASSWORD` y `kestra.env` con `KESTRA_ADMIN_EMAIL` y `KESTRA_ADMIN_PASSWORD`. Escribir una asignación literal `NOMBRE=valor` por línea, sin comillas. Kestra y PostgreSQL consumen la misma contraseña de PostgreSQL. El ejemplo público fija ubicaciones. La UI quedará enlazada a `127.0.0.1:8085` y las dependencias internas carecen de puertos publicados.
3. Desde la raíz ejecutar `sh infra/preflight.sh`, luego `docker compose config --quiet`. Con capacidad y autorización, `docker compose up -d --build` cambia estado. Usar `docker compose ps` y `docker stats --no-stream` para comprobar salud. Importar `kestra/ingesta.yml` en la UI de Kestra y ver que el namespace sea `pset4.sintetico`.
4. Tras autorizar Snowflake, confirmar la cuenta académica. Asignar `PSET4_ACCOUNT_IDENTIFIER` y `PSET4_ACCOUNT_LOCATOR` en la sesión administrativa. Ejecutar el bootstrap y, tras su confirmación, el script de identidad con la **clave pública** del usuario. El bootstrap falla si ya existen los objetos propuestos. Si un DDL se completa antes de un fallo, revisar los objetos antes de reanudar el aprovisionamiento. En el directorio externo del bridge guardar `destino.json` a partir de `snowflake/destino.example.json`, una `private_key.p8` cifrada y `passphrase`. Verificar el destino desde el rol de servicio antes de activar `PSET4_ENABLE_SNOWFLAKE=1`. Fijar `PSET4_WRITE_COHORTS=2019` durante la Fase 2.3 y volver a deshabilitar escrituras al terminar la comprobación.
5. Ejecutar en Kestra `modo=cargar` solo con cohortes de la lista autorizada en el gate. En un destino limpio, empezar por una cohorte y conciliar RAW, dbt, Spark y OBT. Las ventanas siguientes se seleccionan del inventario. Cerrar el gate después de obtener la evidencia.

La verificación de dependencias usa versiones fijas para CPython 3.12 sobre Linux x86-64. Las imágenes están fijadas por versión. La disponibilidad de sus capas, wheels Linux, artefactos en ejecución y picos reales se confirman en el primer build autorizado.

## Frecuencias y prueba de calendario

La cohorte anual describe la partición de una población histórica que ya cerró. El primer día de mes a las 03:00 en `America/Guayaquil`, Kestra revisa la integridad de ambas fuentes congeladas y registra el recibo de control sin escrituras. La revisión mensual ofrece un control periódico de disponibilidad y huellas para una fuente que carece de nuevas llegadas recurrentes. Las cohortes históricas se incorporan mediante una orden explícita por ventana.

Para la demostración acotada, ejecutar `python infra/prepare_schedule.py > ingesta-demostracion.yml`. El YAML habilita un único minuto UTC, aproximadamente cuatro minutos en el futuro. Importar o actualizar el flujo antes de ese minuto. Esperar el disparo registrado por Kestra y guardar el ID, la hora, el trigger y el recibo. La demostración generada usa `validar` y se desactiva al finalizar. Restaurar el flujo original al terminar. [Schedule de Kestra](https://kestra.io/plugins/core/trigger/io.kestra.plugin.core.trigger.schedule).

Para reproducir la carga programada de la Fase 2.4 en un destino preparado con 2019 y 2020 pendiente, verificar primero el ledger por lectura. Abrir el gate para 2020 y generar la revisión temporal con `python infra/prepare_schedule.py --cargar-2020`. Desplegarla antes de la hora indicada en `when`, esperar el disparo del scheduler y archivar sus resultados. Restaurar `kestra/ingesta.yml` y cerrar el gate antes de releer las dos cohortes.

Para recuperar ventanas históricas, ejecutar `python3 -B -m infra.operar inventario` con el gate cerrado. El resultado separa `pendientes_publicacion` y `pendientes_verificacion`. Para años todavía sin publicar, una ejecución autorizada usa `cargar --verificar-ventanas` con la lista anual pendiente. Cada ventana debe superar su relectura independiente antes de que comience la siguiente. Si la publicación quedó confirmada y falló la verificación, ejecutar `python3 -B -m infra.operar ejecutar reconciliar AÑO` con el gate cerrado. Se pueden pasar varios años. Kestra lista cada ventana como `SIN_PUBLICACION`, `YA_VERIFICADA` o `VERIFICADA`. El linaje pasado permanece en Snowflake y la nueva ejecución queda en el recibo de verificación. Una instalación sin esos recibos puede volver a cotejar con seguridad toda la lista publicada.

La conciliación integral usa `docker compose exec -T bridge python3 -m ingesta.verificar_snowflake population ETIQUETA --years AÑOS` con el gate cerrado. Los resultados quedan en `/gold/verificacion/ETIQUETA/`. Descargar el directorio y cotejarlo desde la raíz con `python3 -B -m tests.reconciliar_aceptacion DIRECTORIO_RELECTURA LINEA_BASE_2019`. [Informe y evidencias de la Fase 2.4](fase_2_4.md).

La frecuencia de predicción se justificará con la decisión de negocio, el volumen y la latencia del PSet #1. Se reserva el hold-out histórico de 2024 con sus claves, fechas y etiquetas originales, sin incorporarlo a nuevas decisiones de selección. La futura simulación priorizará cohortes sintéticas posteriores e independientes. Se fijarán antes de la simulación la semilla, el manifiesto, las ventanas por fecha de emisión y el corte de observación. Cada resultado solo estará disponible para evaluación desde emisión + 91 días. La generación de esas cohortes queda para una fase posterior. El calendario de revisión histórica es independiente del ciclo de predicción.

## Protocolo de reproducción limpia en Linux

1. Usar un host Linux x86-64 con Docker Engine, Compose V2, Python 3.12 e `iproute2` para `ss`. La versión de Compose debe reconocer `env_file.format: raw`. Ejecutar `sh infra/preflight.sh` antes de abrir el puerto. En un host compartido usar un nombre de proyecto y puerto libres por medio de `COMPOSE_PROJECT_NAME` y `PSET4_HTTP_PORT`. Trabajar con recursos nuevos identificados por ese nombre.
2. Usar `.env.example` como plantilla de ajustes de Compose. Configurar `PSET4_POSTGRES_ENV`, `PSET4_KESTRA_ENV` y `PSET4_SNOWFLAKE_DIR` como rutas Linux externas al proyecto. Dejar el gate en 0 y la lista de cohortes vacía. Preparar los env files con el formato del apartado de arranque. El montaje Snowflake debe ser legible por UID 185. Un directorio vacío vale para validar la fuente.
3. Ejecutar `docker compose config --quiet` y `docker compose up -d --build`. Confirmar salud con `python3 -B -m infra.operar estado`. Validar el YAML con `python3 -B -m infra.operar flujo validar` y crear el flujo con `python3 -B -m infra.operar flujo crear`. Probar `python3 -B -m infra.operar ejecutar validar 2019 2020 2021 2022 2023 2024`. Esta parte puede reproducirse sin una sesión Snowflake.
4. Una reproducción con escritura requiere una cuenta y un destino expresamente autorizados. Preparar allí el bootstrap y la identidad según los scripts administrativos. Leer el inventario desde el rol de servicio. Habilitar en Bridge solo cada cohorte aprobada y seguir la secuencia 2019, 2020 programada y ventanas restantes. Restaurar la revisión habitual y cerrar el gate antes de la reconciliación independiente. Mantener separados los recursos originales del PSet.
5. Guardar cada ejecución con `python3 -B -m infra.operar ejecucion ID`, sus hijos con `python3 -B -m infra.operar iteraciones ID` y sus cuerpos HTTP con `python3 -B -m infra.operar salida ID_ITERACION ID_TAREA`. Los archivos dbt y las consultas quedan en `/gold/ID/AÑO/evidencia/`. Los logs Spark quedan en `/spark-out/ID/AÑO/evidencia/`. Usar `docker compose cp` para incorporar los artefactos que se quieran conservar. El operador de Fase 2.5 `python3 -B -m infra.evidencias recuperar` se refiere específicamente a las ejecuciones históricas documentadas.
6. Para tests locales, crear el entorno Python del proyecto según el README. Como alternativa aislada, construir la imagen Bridge con una etiqueta de prueba y ejecutar `python3 -B -m unittest discover -s tests -v` con el proyecto montado en solo lectura y `--network none`. Mantener separados los negativos SQL de Snowflake, que se ejecutan con `python3 -B -m infra.pruebas_sql` contra la cuenta autorizada y con el gate cerrado.

En la Fase 2.5 se validaron la configuración y el YAML, se construyó una imagen de prueba y se hicieron pruebas aisladas en el motor Linux disponible. El protocolo completo, desde instalación en otro host hasta escritura en un destino limpio, queda para una auditoría autorizada.
