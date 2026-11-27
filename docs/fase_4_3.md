# Fase 4.3 · Monitoreo académico

## Protocolo congelado

El commit `2c8cf6c` fijó umbrales y semillas antes de ejecutar el flujo. Se usaron las 9.510 filas de desarrollo del champion v1 como referencia, sin ajustar modelos. El trabajador leyó directamente en Snowflake predicciones, etiquetas y ledger de los ocho lotes aprobados. Comprobó huellas, claves, versión y disponibilidad a día 91 antes de calcular. La relectura y la exportación preservaron los sellos de Fase 4.2. [Política](../config/monitoreo_fase_4_3.json) · [Referencia y fuentes](evidencia/fase_4_3/referencia.json).

- **PSI.** Cortes en los quintiles del entrenamiento para numéricas, extremos abiertos y faltantes en un intervalo aparte. Para categóricas, se usa la unión de categorías observadas, incluidos faltantes. Se suma 0,5 a las celdas para evitar logaritmos de cero. 0,10 es vigilancia descriptiva y 0,25 es el umbral práctico de alerta, junto con evidencia estadística. Los cortes de PSI son heurísticos. [Uso aplicado de PSI](https://support.sas.com/resources/papers/proceedings10/288-2010.pdf) · [Propiedades estadísticas del PSI](https://files.wmich.edu/s3fs-public/attachments/u730/2022/PSIfinal.pdf).
- **Contrastes.** KS bilateral para numéricas. En soportes discretos pequeños se simula la asignación condicional con 2.999 remuestreos para conservar empates. Para otras numéricas se usa KS exacto bajo el supuesto continuo y se interpreta la p como aproximada si hay empates. Se contrasta Pearson en categóricas con esperados suficientes y Monte Carlo con márgenes fijos si algún esperado es menor que cinco. Para la alerta se exige p de Holm inferior a 0,05 por familia de ocho features del lote y PSI de al menos 0,25. La corrección se aplica dentro de cada lote. [KS](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.ks_2samp.html) · [Chi-cuadrado](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.chi2_contingency.html).
- **Muestras e intervalos.** Se requieren al menos 30 casos para usar el contraste como señal y 25 casos no nulos por muestra en KS. Con ambas clases se calcula ROC-AUC. El IC95 % percentil estratificado usa 1.200 réplicas y exige diez casos por clase para estabilizar la lectura. La comparación de desempeño usa los tres folds temporales de logística aprobados, con media 0,570464 y DE muestral 0,002261. El piso de seguimiento fue 0,565943. Es una referencia de control, con distinta composición y tamaño que los lotes.
- **Sistema y dominio.** Se reportan filas, decisiones, bins de score, latencias p50/p95, códigos de transporte y calidad por feature. Cada lote aporta una medición de cómputo batch, así que sus dos percentiles coinciden. Los tiempos de tarea HTTP de Kestra tienen dos observaciones por lote e incluyen transporte y procesamiento. Los códigos de `/puntuar` provienen de 17 solicitudes reales y se separan de `/predecir`, que no recibió tráfico atribuible a esta simulación. Para `/predecir`, percentiles y errores quedan sin dato. Se separan los valores fuera del contrato, fuera del rango observado de entrenamiento y las categorías desconocidas.

## Alertas y revisión de desempeño

| Métrica y condición | Ventana | Severidad | Destinatario y acción |
|---|---|---|---|
| PSI ≥ 0,25 y p de Holm < 0,05 | Lote maduro | Aviso | Responsable de datos académico. Contrastar distribución y estacionalidad. |
| Violación de dominio o categoría desconocida | Lote maduro | Alta | Responsable de datos académico. Revisar fuente y bloquear los casos inválidos. |
| Al menos un 4xx o 5xx inesperado de `/puntuar` | Transporte del lote | Alta | Operación técnica. Revisar logs y reconciliar ledger. |
| 5xx provocado durante ensayo confirmado | Transporte del lote | Info | Operación técnica. Conservar recibo del retry. |
| p95 batch > 500 ms con al menos cinco mediciones | Lote | Aviso | Operación técnica. Revisar capacidad. |
| Costo champion al 10 % supera al de la regla por ≥ 0,05 | Lote maduro | Aviso | Responsable de modelo. Revisar priorización y errores por segmento. |
| Extremo superior del IC95 % de AUC por debajo de media CV − 2 DE | Lote maduro | Aviso | Responsable de modelo. Revisar etiquetas, casos y desempeño. |
| Pérdida de AUC confirmada y brecha de costo en dos lotes maduros seguidos | Dos lotes consecutivos | Alta | Responsable de modelo. Abrir revisión humana de un futuro ajuste. |

Los avisos se publican en el buzón académico de Snowflake y se visualizan en el tablero. Los destinatarios son roles funcionales del proyecto. La deriva de datos por sí sola nunca habilita el reentrenamiento. La coexistencia de cambios de distribución y costo es una señal de impacto observado. La posible deriva conceptual se reserva para deterioro confirmado y repetido con etiquetas maduras, y requeriría revisar la relación entre features y target. La intervención sintética cambió el área y el mecanismo de pago en el mismo lote, lo que limita la atribución. [Reglas](../monitoreo/alertas.py).

## Resultados verificados

Kestra ejecutó `228xp627LMTie9qND5p0K0` y la repetición `5VJ39NEAzHeYgLxFt3cQtx` con estado `SUCCESS`. Snowflake conservó **ocho filas de MONITOREO y 21 filas de ALERTAS**, la ejecución original y todas las huellas al repetir. Los permisos del usuario de servicio se comprobaron antes de escribir. La transacción tomó el bloqueo de su propio esquema y confirmó juntos los registros y las alertas. [Primera ejecución](evidencia/fase_4_3/kestra-principal.json) · [Repetición](evidencia/fase_4_3/kestra-repeticion.json) · [Relectura e idempotencia](evidencia/fase_4_3/verificacion-persistencia.json) · [Permisos](evidencia/fase_4_3/permisos.json).

En el **lote 08**, el PSI de log-área fue **0,609** y KS fue 0,393, con p de Holm inferior a 0,00001. El log-importe también activó una alerta con PSI 0,407 y p de Holm 0,00145. El costo fue 1,854167 para champion y 1,770833 para la regla, una brecha de **+0,083333**. Su ROC-AUC fue 0,571157, con IC95 % de [0,398435, 0,740085]. Estos datos confirman la señal de distribución y el impacto de costo observado. Quedó sin activarse el disparador de reentrenamiento. El lote 06 también mostró una brecha de costo de +0,166667. [Deriva por feature](evidencia/fase_4_3/deriva-por-feature.csv) · [Alertas exportadas](alertas.csv).

Se conservaron **14 señales estacionales en los siete lotes sin intervención**, dos en cada lote por seno y coseno del mes. Son falsas detecciones de la intervención si se mide contra ese objetivo puntual. Las distribuciones de mes sí difieren de la referencia anual. El lote 08 también presentó ambas señales estacionales. Hay 18 alertas de datos en total, dos de costo y una informativa por el 503 controlado de la Fase 4.2. Se observaron 15 faltantes, cero valores fuera de contrato o del rango de entrenamiento y cero categorías desconocidas. En el transporte batch hubo cero 4xx y cero 5xx inesperados. El tiempo de cómputo batch observado estuvo entre 11,44 y 14,47 ms por lote. [Métricas exportadas](monitoreo.csv) · [Notebook ejecutado](../notebooks/07_analisis_monitoreo.ipynb).

## Tablero y pruebas

Streamlit 1.55.0 está activo en [el puerto local 8501](http://127.0.0.1:8501). Lee MONITOREO y ALERTAS directamente de Snowflake, con caché de 60 segundos y botón de actualización. El marcador y la nota de seguimiento se conservan en la sesión del tablero y sirven para un futuro hito. Los cinco paneles cubren sistema, modelo, negocio, datos y alertas. [Compose](../docker-compose.monitoreo.yml) · [HTTP del tablero](evidencia/fase_4_3/tablero-http.json).

Pasaron las seis pruebas unitarias. La prueba de interfaz en Docker consultó Snowflake y renderizó la alerta de área del lote 08, el 503 controlado del lote 01 y el marcador de seguimiento. La interfaz y su endpoint de salud devolvieron HTTP 200. El notebook se ejecutó con resultados y gráficos guardados. El cierre verificó nueve servicios saludables, 6,23 GiB libres y aliases `champion=1` y `challenger=2`. [Pytest](evidencia/fase_4_3/pytest.xml) · [Prueba del tablero](evidencia/fase_4_3/tablero-apptest.json) · [Notebook ejecutado](evidencia/fase_4_3/ejecucion-notebooks.json) · [Servicios y aliases](evidencia/fase_4_3/servicios-cierre.json).

El build del tablero resolvió pandas 2.3.3 y protobuf 6.33.6 para cumplir las dependencias de Streamlit y pasó `pip check`. El ajuste quedó en la imagen separada de visualización. Las seis pruebas y la doble ejecución de Kestra se efectuaron con el entorno analítico y el trabajador originales de la fase. [Build local](evidencia/fase_4_3/build-tablero/proceso.log).

## Capturas y pendientes

| N.º | Captura |
|---:|---|
| 55 | Kestra · flujo de monitoreo, ejecuciones principal y repetición `SUCCESS`, y cuerpo del recibo con reutilización. |
| 56 | Snowsight · ocho registros de MONITOREO, 21 de ALERTAS y Query IDs de relectura. |
| 57 | Tablero · pestaña Sistema, con p50/p95, `/puntuar` y la nota de `/predecir`. |
| 58 | Tablero · Modelo y Negocio del lote 08, con AUC, intervalo y brecha de costo. |
| 59 | Tablero · Datos y deriva del lote 08 y alerta de área en el buzón. |
| 60 | Notebook · mapa PSI y señales de mes en los lotes regulares. |
| 61 | Tablero · seguimiento para futuro reentrenamiento, sin lotes elegibles, y resultados de las pruebas. |

Queda incorporar las capturas. El buzón tiene destinatarios funcionales y queda disponible en el tablero. La revisión humana y un eventual reentrenamiento corresponden a otro hito.
