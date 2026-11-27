# Exportaciones del ensayo aislado 4.7A

Los CSV principales de [corridas](../../corridas.csv) y [reentrenamientos](../../reentrenamientos.csv) incluyen ambos registros e identifican el entorno. [Predicciones](../../predicciones.csv), [monitoreo](../../monitoreo.csv) y [alertas](../../alertas.csv) describen el escenario original. Cada CSV de esta carpeta conserva el detalle del ensayo aislado e identifica el escenario como `aislado_4_7a_desempeno`.

| Archivo | Filas | Procedencia |
|---|---:|---|
| [corridas.csv](corridas.csv) | 1 | Run de ajuste del Registry aislado de MLflow |
| [predicciones.csv](predicciones.csv) | 2.250 | Tres lotes sintéticos. Scores sellados, maduración revalidada contra las huellas de la ejecución y scores de ambos modelos en el hold-out |
| [monitoreo.csv](monitoreo.csv) | 2 | Dos filas de MONITOREO del ledger aislado |
| [alertas.csv](alertas.csv) | 13 | ALERTAS del ledger aislado, con identidad, huella y una alerta autorizante |
| [reentrenamientos.csv](reentrenamientos.csv) | 1 | Ajuste, evaluación pareada y decisión aprobada en EVENTOS |

Reproducir en el host que conserva el escenario con `python -m fase47a.exportar`. Lee los sellos, la custodia y la réplica aislada. Las exportaciones contienen resultados y claves sintéticos. La captura disponible del servicio y los recibos completos están en el [informe de 4.7A](../../fase_4_7a.md).
