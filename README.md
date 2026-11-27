# PSet #4 · Pipeline sintético y evidencias

La fuente congelada contiene 12.000 obligaciones y 18.988 movimientos sintéticos. Kestra ejecutó el recorrido fuente → RAW → Bronze → Silver → Gold → Spark → OBT en `PSET4_SINTETICO`. La relectura confirmó 12.000 claves únicas, 20 columnas y paridad de contenido con la referencia de aceptación. El calendario habitual está en modo `validar`. La Fase 2.5 incluye un modo de reconciliación de verificaciones pendientes y un paquete para comprobar las evidencias sin servicios activos. [Ejecución integral](docs/fase_2_4.md) · [Cierre de auditoría](docs/fase_2_5.md).

## Comprobaciones locales

Ejecuta estas comprobaciones desde la raíz. Python 3.12 crea y usa un entorno del propio proyecto.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/python -B -m tests.acceptance
.venv/bin/python -B -m tests.diagnosticar_calidad
sh -n infra/preflight.sh
```

Para verificar una OBT producida en la fase de ejecución, pasar los seis archivos Parquet tipados a `python -B -m tests.acceptance --produced FILE ...`. El verificador compara las 20 columnas por clave y exige la huella histórica normalizada. La referencia está en `tests/fixtures/`, fuera de las imágenes de ejecución.

`python3 -B -m infra.evidencias verificar` verifica el manifiesto y el ZIP con la biblioteca estándar, sin Docker, Kestra ni Snowflake. Para una copia separada del ZIP, usar `python3 -B -m infra.evidencias verificar-zip /ruta/paquete-publico.zip`.

## Proyecto y operación

- [Contratos, claves, calendario temporal y features](docs/contrato_datos.md).
- [Orquestación, puente, destino y promoción](docs/arquitectura.md).
- [Preflight, secretos externos, comandos de operación y protocolo de reproducción limpia](docs/operacion.md).
- [Observaciones del PSet #2 y estado de verificación](docs/cambios.md).
- [Informe de la fase, árbol de archivos y resultados](docs/fase_2_1.md).
- [Despliegue Linux, prueba programada y pantallas de evidencia](docs/fase_2_2.md).
- [Relectura de 2019, paridad e idempotencia](docs/fase_2_3.md).
- [Diagnóstico cuantitativo, cobertura de pruebas y conciliación](docs/calidad_fase_2_5.md).

El enunciado exige además notebooks, experimentación desde la OBT nueva, registro MLflow, API, simulación de producción, monitoreo, reentrenamiento, CI/CD y entregables finales. Esas rutas se incorporarán en sus respectivas fases. El Compose actual define servicios y redes internas que permiten añadirlos sin cambiar las interfaces de ingesta.
