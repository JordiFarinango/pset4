with raw_o as (select * from {{ source('eventos_sinteticos', 'obligaciones') }}),
     raw_m as (select * from {{ source('eventos_sinteticos', 'movimientos') }}),
     ledger as (select * from {{ source('eventos_sinteticos', 'ledger_particiones') }}),
     raw_conteos as (
         select o.lote_id, o.anio_fiscal, count(distinct o.obligacion_id) as obligaciones,
                count(m.movimiento_id) as movimientos
         from raw_o o
         left join raw_m m on m.lote_id = o.lote_id and m.obligacion_id = o.obligacion_id
         group by o.lote_id, o.anio_fiscal
     ), esperados as (
         select sum(raw_obl_rows) as obligaciones, sum(raw_mov_rows) as movimientos
         from ledger
     ), observados as (
         select 'raw' as capa, (select count(*) from raw_o) as obligaciones,
                (select count(*) from raw_m) as movimientos
         union all
         select 'bronze', (select count(*) from {{ ref('br_obligaciones') }}),
                (select count(*) from {{ ref('br_movimientos') }})
         union all
         select 'silver', (select count(*) from {{ ref('sl_obligaciones') }}),
                (select count(*) from {{ ref('sl_movimientos') }})
         union all
         select 'gold', (select count(*) from {{ ref('fct_obligaciones') }}),
                (select count(*) from {{ ref('fct_movimientos') }})
     )
select 'raw_movimiento_huerfano' as falla, m.movimiento_id as referencia
from raw_m m
left join raw_o o on o.lote_id = m.lote_id and o.obligacion_id = m.obligacion_id
where o.obligacion_id is null
union all
select 'ledger_no_concilia_raw', coalesce(l.lote_id, r.lote_id) || ':' || to_varchar(coalesce(l.anio_fiscal, r.anio_fiscal))
from ledger l full outer join raw_conteos r on r.lote_id = l.lote_id and r.anio_fiscal = l.anio_fiscal
where l.raw_at is null or r.lote_id is null or l.raw_obl_rows <> r.obligaciones
   or l.raw_mov_rows <> r.movimientos
union all
select 'conteos_capa', c.capa
from observados c cross join esperados e
where c.obligaciones <> coalesce(e.obligaciones, 0) or c.movimientos <> coalesce(e.movimientos, 0)
