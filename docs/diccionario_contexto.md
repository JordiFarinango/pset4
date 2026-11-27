# Contexto sintético y estrella Gold

| Campo | Valores y significado académico | Nulos |
|---|---|---|
| `ZONA_SIMULADA` | `Z1`, `Z2`, `Z3`. Niveles simulados de valor base por m² en el generador. | Prohibidos |
| `USO_PREDIO` | `RESIDENCIAL`, `COMERCIAL`, `MIXTO`. Usos ficticios de la simulación. | Prohibidos |
| `CANAL_NOTIFICACION` | `DIGITAL`, `PAPEL`, `PRESENCIAL`. Canal ficticio a emisión. | Permitidos, 231 en la fuente |
| `PLAZO_DIAS_SIMULADO` | 30, 45 o 60. Atributo ficticio a emisión. La etiqueta tiene horizonte fijo de 90 días. | Prohibidos |
| `AREA_M2` | Área simulada en m² a escala 2, con faltantes generados intencionalmente. | Permitidos, 438 en la fuente |

Gold posee dos hechos. `FCT_OBLIGACIONES` tiene una fila por `(LOTE_ID, OBLIGACION_ID)`. `FCT_MOVIMIENTOS` tiene una fila por `(LOTE_ID, MOVIMIENTO_ID)` y referencia la obligación con `(LOTE_ID, OBLIGACION_ID)`. Una obligación corresponde a cero o más movimientos.

`DIM_FECHA` tiene una fila por fecha UTC. `FECHA_EMISION_KEY` y `FECHA_EVENTO_KEY` representan roles diferentes de la misma dimensión. Cada hecho alcanza exactamente una fecha en su rol. `DIM_CONTEXTO_SINTETICO` tiene una fila por combinación de zona, uso y canal. Cada obligación alcanza exactamente una combinación por `CONTEXTO_KEY`, derivada por SHA-256. El marcador interno `~` representa el canal nulo solo en el cálculo de la clave. El atributo queda nulo.

Los códigos `F`, `A`, `AB` y `FA` constan como observados en la auditoría PSet #2. Su significado y el catálogo externo siguen pendientes de validación. El generador define los valores de todos los campos del catálogo sintético.
