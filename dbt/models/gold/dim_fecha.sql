with fechas as (
    select fecha_emision_key as fecha_key from {{ ref('sl_obligaciones') }}
    union
    select fecha_evento_key as fecha_key from {{ ref('sl_movimientos') }}
)
select fecha_key, year(fecha_key) as anio, month(fecha_key) as mes, day(fecha_key) as dia
from fechas
