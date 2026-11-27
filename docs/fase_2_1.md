# Informe de entrega · Fase 2.1

**Raíz del proyecto final**

```text
C:\Users\PC\Documents\Codex\2026-11-10\pset-2-verificar-conexi-n-con\pset_4
```

Se comprobó con elementos ocultos visibles que el directorio estaba vacío antes de implementar. La raíz coincide con el directorio abierto en Codex. Los proyectos `pset_2` y `pset_3` son hermanos según las rutas de la auditoría y se consultaron en modo lectura.

## Árbol de la fase

```text
pset_4/
├── .dockerignore
├── .env.example
├── .gitignore
├── docker-compose.yml
├── README.md
├── requirements.txt
├── config/
│   ├── contrato_v1.json
│   ├── generacion_v1.json
│   ├── obt_schema_pset3_v1.json
│   └── procedencia_v2.json
├── data/synthetic_v1/
│   ├── manifest.json
│   ├── movimientos.parquet
│   ├── obligaciones.parquet
│   └── partitions.json
├── dbt/
│   ├── dbt_project.yml
│   ├── profiles.yml
│   ├── macros/schema_exacto.sql
│   ├── models/
│   │   ├── sources.yml
│   │   ├── schema.yml
│   │   ├── bronze/{br_movimientos,br_obligaciones}.sql
│   │   ├── silver/{sl_movimientos,sl_obligaciones}.sql
│   │   └── gold/{dim_contexto_sintetico,dim_fecha,fct_movimientos,fct_obligaciones}.sql
│   └── tests/calidad_y_grano.sql
├── docs/
│   ├── arquitectura.md
│   ├── cambios.md
│   ├── contrato_datos.md
│   ├── diccionario_contexto.md
│   ├── fase_2_1.md
│   └── operacion.md
├── infra/
│   ├── Dockerfile.bridge
│   ├── Dockerfile.spark
│   ├── constraints-linux.txt
│   ├── exchange.py
│   ├── preflight.sh
│   ├── prepare_schedule.py
│   ├── requirements-bridge.txt
│   └── runner.py
├── ingesta/{snowflake_io,worker}.py
├── kestra/{application.yaml,ingesta.yml}
├── snowflake/{01_bootstrap.sql,02_identidad.sql,03_verificacion.sql,destino.example.json}
├── spark/{build_obt_pset4.py,obt.sql,worker.py}
├── src/{contrato_datos,contratos,datos,pipeline,sinteticos}.py
└── tests/
    ├── __init__.py
    ├── acceptance.py
    ├── fixtures/obt_pset3.parquet
    └── test_contrato.py
```

## Procedencia y decisiones

- **PSet #3.** Se copiaron el generador `src/sinteticos.py`, `FeatureSpec` de `src/contratos.py`, la configuración del generador, el contrato Snowflake de OBT v1, el manifiesto, las claves e índices históricos y los tres Parquet de la población. Se compararon los nueve archivos copiados con los SHA-256 del manifiesto de entrega v2. El detalle de los nombres originales y los hashes está en `config/procedencia_v2.json`. Se extrajo la función de huella de `src/datos.py`. Las transformaciones de emisión adaptan `derive_features` de `src/analisis.py` a una proyección explícita de ocho campos.
- **PSet #2.** Se adaptaron los patrones de `docker-compose.yml` y `kestra/application.yaml` para PostgreSQL y Kestra, de `ingesta/load_raw.py` para confirmar datos y ledger juntos, de `dbt/models/` para las capas y la estrella, y de `spark/build_obt.py` y `spark/publish_obt.py` para grano, agregación por obligación y publicación transaccional. La implementación del PSet #4 usa contratos y categorías sintéticos.
- **Estudios previos.** Las 396 corridas históricas se ejecutaron desde `LOCAL_PARQUET`, según `pset_3/docs/cierre/informe_final.md` y la documentación pública del estudio. El estudio complementario registró 42 corridas para siete candidatos desde una lectura real de Snowflake. Esa lectura usó snapshots del PSet #3. La procedencia desde una OBT construida por Kestra, dbt y Spark se acreditará con evidencia del nuevo pipeline.

## Resultados de las comprobaciones autorizadas

| Verificación | Resultado observado |
|---|---|
| Población y perfil de fuente | 12.000 obligaciones con clasificación `SYNTHETIC` y 18.988 movimientos en seis cohortes. Se conservaron 438 nulos de área y 231 de canal. Hubo 18.349 pagos, 457 reversos y 182 administrativos. |
| Cohortes por emisión y movimientos asociados | 3.229 en 2019 · 3.220 en 2020 · 3.174 en 2021 · 3.161 en 2022 · 3.010 en 2023 · 3.194 en 2024. |
| SHA-256 de contenido histórico v1 | Obligaciones `dc42896f380d67fd6beaa9900cbd3c1d112d20d2a817f4e681fda9c8cfcf327c`.<br>Movimientos `5beaad2eb05356778b27a96e0973845634fa6597c7a542ad621e8bb9b0542769`.<br>Referencia OBT `2b7d72b7735e63c83e8763ca131468bf0687c1ec24b100cd969de95064e69c55`. |
| Particiones temporales | Coincidieron índices y claves ordenadas con el histórico, incluida la pertenencia exacta a cada fold. Desarrollo 9.510, hold-out 2.000, embargo 490. Folds 3.513/2.000, 5.487/2.000 y 7.514/1.510. |
| Pruebas unitarias | **9/9**. Incluyen días 90/91, maduración, signo, cero administrativo, igualdad de features al agregar eventos, rechazo de etiqueta alterada, precisión decimal, DDL local, destino y red. La consulta de target se probó con datos pequeños en SQLite y funciones de fecha equivalentes. |
| Compatibilidad estática | `docker compose config --quiet` validó las rutas de prueba públicas. `dbt parse` validó 8 modelos y 8 pruebas con core 1.11.11 y adaptador 1.11.3. La sintaxis de Python, JSON y shell pasó. El inventario de escucha TCP mostró disponible el puerto 8085. |

## Infraestructura y alcance comprobado

[Arquitectura](arquitectura.md) documenta HTTP privado, recibos, volúmenes de Parquet y promociones hacia `PSET4_SINTETICO`. [Operación](operacion.md) incluye inventario académico, comandos exactos de lectura y detención futura, límites de memoria, preflight y prueba de calendario acotada. [Cambios](cambios.md) registra las siete observaciones del PSet #2 y evidencia faltante.

Con la memoria de la auditoría, el umbral de despliegue aún no se cumple. La compatibilidad de los contenedores, el disparo real, la ejecución de dbt y Spark y las promociones se verificarán en la siguiente fase. Esta entrega se limitó a archivos y pruebas locales. No se arrancaron, detuvieron ni eliminaron contenedores o volúmenes, no se abrieron conexiones a SQL Server municipal o Snowflake, no se ejecutó SQL de aprovisionamiento y no se realizó ninguna publicación Git.

## Siguiente fase

Tras autorizar el despliegue, confirmar capacidad y arrancar con la escritura apagada. Importar el flow y registrar el primer disparo programado auténtico. Tras autorizar el destino y las escrituras, procesar una cohorte, verificar la misma cohorte al repetir, inducir un fallo transitorio controlado y comprobar que añadir la segunda deja intacta la primera. Completar los seis períodos y exigir paridad por clave de las 20 columnas y huella v1 antes de reutilizar la OBT en los estudios de MLflow.
