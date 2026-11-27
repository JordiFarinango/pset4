select m.*,
       cast(m.importe_cent / 100::number(3,0) as number(16,2)) as importe_decimal
from {{ ref('sl_movimientos') }} m
