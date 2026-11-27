select o.*
from {{ source('eventos_sinteticos', 'obligaciones') }} o
join {{ source('eventos_sinteticos', 'ledger_particiones') }} l
  on o.lote_id = l.lote_id and o.anio_fiscal = l.anio_fiscal
where l.raw_at is not null
