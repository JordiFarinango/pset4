select
    b.*,
    to_date(convert_timezone('UTC', fecha_emision_declarada)) as fecha_emision_key,
    sha2(concat(zona_simulada, '|', uso_predio, '|', coalesce(canal_notificacion, '~')), 256) as contexto_key
from {{ ref('br_obligaciones') }} b
