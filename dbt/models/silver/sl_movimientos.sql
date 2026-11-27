select
    b.*,
    to_date(convert_timezone('UTC', fecha_evento)) as fecha_evento_key
from {{ ref('br_movimientos') }} b
