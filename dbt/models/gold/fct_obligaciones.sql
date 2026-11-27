select o.* exclude (zona_simulada, uso_predio, canal_notificacion)
from {{ ref('sl_obligaciones') }} o
