select m.*
from {{ source('eventos_sinteticos', 'movimientos') }} m
join {{ ref('br_obligaciones') }} o
  on m.lote_id = o.lote_id and m.obligacion_id = o.obligacion_id
