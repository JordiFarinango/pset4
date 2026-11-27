# Fase 4.2 · Simulación académica de producción

## Población y calendario

El plan se congeló en el commit local `3b58698` antes de generar la población. Se reservaron ocho semanas UTC de 2027, desde el 4 de enero hasta el corte de emisión del 1 de marzo. Por semana se eligieron 48 claves según su orden lexicográfico, usando solo las fechas de emisión y los identificadores. El manifiesto autentica la configuración, el código generador, las emisiones y las etiquetas cifradas por lote. Las 384 claves tienen intersección cero con la OBT histórica y la reserva de 2025–2026. [Plan](../config/produccion_fase_4_2.json) · [Manifiesto](evidencia/fase_4_2/manifiesto.json).

Se reutilizó `mc-eventos-v1` con semillas 90527113 (semanas 01–07) y 60594073 (semana 08). El último lote elevó de 5,00 a 5,45 la media logarítmica del área. También aumentó de 58 a 90 días el parámetro de escala de llegadas de oportunidades de pago. El primer cambio estresa el rango de una feature de emisión. El segundo cambia el mecanismo del resultado a 90 días. Ambos quedaron fijados antes de ver las métricas. La comparación describe el efecto conjunto y usa solo 48 casos del régimen inducido. Las restantes cohortes reservadas de 2028 y 2029 quedan disponibles para los hitos posteriores.

## Ejecución y control temporal

El servicio batch reutilizó la imagen de FastAPI y el cargador del Registry. El flujo de Kestra ejecuta un lote por vez. Cada tarea consultó las emisiones desde Snowflake, validó las ocho features y puntuó en bloque con logística champion v1 y la regla académica. Los registros incluyen clave de obligación, lote, versión, run ID, SHA, ejecución original, Query ID de las emisiones y linaje de entrenamiento hasta OBT y Gold. El servicio se incorporó a las redes existentes mediante un Compose separado y quedó sin puerto publicado. [Flujo](../kestra/produccion_lotes.yml) · [Compose](../docker-compose.produccion.yml).

La puntuación se cierra el lunes posterior a cada ventana de emisión. Se sellan scores y decisiones por clave antes de abrir la custodia. Cada target representa el saldo al día 90 y lleva la fecha individual de disponibilidad `emisión + 91 días`. El operador de maduración consolida una vez a la semana, después de que todas las obligaciones del lote hayan alcanzado el día 91. El contenedor de puntuación dispone de emisiones y manifiesto. La clave y los archivos cifrados permanecen en el host. Solo tras el gate temporal y la verificación del ledger se descifra el lote permitido y se transmite al escritor por stdin. [Priorización sellada](evidencia/fase_4_2/sello-priorizacion.json) · [Bloqueo anticipado](evidencia/fase_4_2/prueba-bloqueo.json) · [Recibos de maduración](evidencia/fase_4_2/maduracion.json).

Los permisos del usuario de servicio se cotejaron antes de cargar. El nuevo esquema `PSET4_SINTETICO.SIMULACION_ACADEMICA` concede SELECT/INSERT en las tablas de datos y ledger, y SELECT/UPDATE en su propio control. Cada etapa actualiza la fila de control dentro de una transacción, relee por lote y huella e inserta el conjunto mediante una única sentencia con `FLATTEN`. El ledger se confirma en la misma transacción. Si falla la respuesta después del COMMIT, Kestra reintenta y devuelve el resultado original. [SQL aplicado](../snowflake/fase_4_2_aprovisionar.sql) · [Permisos](evidencia/fase_4_2/permisos.json) · [Carga de emisiones](evidencia/fase_4_2/carga.json).

La política aplica `floor(n semanal × cupo)`, orden descendente por score y desempate por SHA-256 de lote y obligación. La recomendación individual usa el umbral 0,54 y queda separada del ranking. Se comparan el champion, la regla académica y no actuar sobre las mismas claves, con 10 % como cupo principal y sensibilidad al 5 % y al 20 %. El costo por obligación usa `(FP + 3 × FN)/N`. Las acciones municipales reales permanecen deshabilitadas.

## Resultados verificados

- La ejecución principal `7idsgj0DomUvTD6g9Mxsn6` y la repetición `5IbK5tlRSG5TfT81HOtm5w` terminaron en `SUCCESS`, con ocho iteraciones exitosas cada una. En el primer lote se indujo un HTTP 503 después del COMMIT. La nueva solicitud HTTP recuperó la huella y la ejecución originales. El historial de Kestra registra la iteración como exitosa en un intento de tarea. El 503 y el 200 se observan en el log HTTP del trabajador. [Principal](evidencia/fase_4_2/kestra-principal-lotes.json) · [Repetición](evidencia/fase_4_2/kestra-repeticion-lotes.json) · [Logs y Query IDs](evidencia/fase_4_2/worker-query-ids.log).
- La repetición conservó las 384 claves, las huellas y las 16 filas de ledger de carga y puntuación. Tras madurar, la relectura independiente encontró **384 emisiones, 384 predicciones, 384 etiquetas y 24 filas de ledger**. Para cada lote se conciliaron 48 claves únicas, versión 1, una ejecución original, 0 etiquetas elegibles al día 90 y 48 desde el día 91 individual. [Idempotencia](evidencia/fase_4_2/idempotencia.json) · [Relectura Snowflake](evidencia/fase_4_2/cierre-snowflake.json).
- Fueron observadas cero etiquetas en los ocho cortes de puntuación y 48 en cada corte semanal de maduración. El operador rechazó la solicitud anticipada antes de leer la custodia. Los cortes semanales de publicación recorrieron del 12 de abril al 31 de mayo de 2027. [Recibos](evidencia/fase_4_2/maduracion.json) · [Montajes](evidencia/fase_4_2/montajes-sin-custodia.txt).
- La menor RAM libre muestreada durante Kestra fue 6,09 GiB y el pico observado de Kestra fue 82,36 %. Los servicios permanecieron saludables al cierre y los aliases se conservaron en sus valores aprobados. [Recursos principal](evidencia/fase_4_2/recursos-principal.json) · [Recursos repetición](evidencia/fase_4_2/recursos-repeticion.json) · [Cierre](evidencia/fase_4_2/servicios-cierre.json).

| Cupo semanal | Contactos champion / regla | Costo champion | Costo regla académica | Costo sin actuar | Reducción vs. regla |
|---:|---:|---:|---:|---:|---:|
| 5 % | 16 / 16 | 1,567708 | 1,630208 | 1,640625 | 3,83 % |
| 10 % | 32 / 32 | 1,494792 | 1,536458 | 1,640625 | 2,71 % |
| 20 % | 72 / 72 | 1,348958 | 1,411458 | 1,640625 | 4,43 % |

Al cupo principal el champion captó 22 de 210 positivos. Tuvo 10 FP, 188 FN, Precision@K de 68,75 %, Recall@K de 10,48 % y lift de 1,257. La regla captó 18 positivos, con 14 FP y 192 FN. No actuar produjo 210 FN. La reducción del champion fue de 8,89 % frente a no actuar. El resultado corresponde a la población simulada. [Utilidad completa](evidencia/fase_4_2/utilidad.csv) · [Utilidad por semana](evidencia/fase_4_2/utilidad-semanal.csv).

En el lote 08, el log-área medio observado fue 5,59 frente a 4,99 en los siete lotes regulares. La prevalencia sintética subió de 53,27 % a 64,58 %. La distancia KS descriptiva fue 0,420 para log-área y 0,149 para el score champion. En esa semana, al 10 %, el costo champion fue 1,854167 frente a 1,770833 de la regla. La serie conserva Brier, log loss, AP, AUC, faltantes, latencia, prevalencia y costos para el siguiente hito. [Métricas para monitoreo](evidencia/fase_4_2/monitoreo-por-lote.csv).

La exportación CSV procede de una relectura de las tablas físicas de Snowflake. Añade las decisiones de cupo que se habían sellado antes de revelar el target. [Predicciones CSV](predicciones.csv) · [Notebook ejecutado](../notebooks/06_simulacion_produccion.ipynb) · [Recibo del notebook](evidencia/fase_4_2/ejecucion-notebooks.json).

## Capturas y pendientes

| N.º | Vista y evidencia |
|---:|---|
| 48 | Kestra · ejecución principal `7idsgj0DomUvTD6g9Mxsn6` y las ocho iteraciones en `SUCCESS`. |
| 49 | Logs de la primera iteración · respuesta 503 tras COMMIT, nueva solicitud y reutilización de la misma huella. |
| 50 | Kestra · repetición `5IbK5tlRSG5TfT81HOtm5w` y comparación del inventario antes y después. |
| 51 | Snowsight · esquema `SIMULACION_ACADEMICA` y conciliación de emisiones, predicciones, etiquetas y ledger por lote. |
| 52 | Recibos de maduración · solicitud anticipada rechazada, 0 etiquetas en puntuación y 48 al corte de maduración. |
| 53 | Notebook 06 · utilidad bajo los tres cupos y gráficos de prevalencia y área por semana. |
| 54 | MLflow · aliases `champion=1` y `challenger=2` y estado de servicios. |

Las capturas quedan pendientes de incorporación. La serie por lote quedó preparada para el monitoreo posterior. El tablero, las alertas definitivas y el reentrenamiento quedan fuera de esta fase.
