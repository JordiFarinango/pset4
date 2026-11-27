with o as (select * from {{ ref('fct_obligaciones') }}),
     m as (select * from {{ ref('fct_movimientos') }}),
     d as (select * from {{ ref('dim_fecha') }}),
     c as (select * from {{ ref('dim_contexto_sintetico') }})
select 'obligacion_duplicada' as falla, obligacion_id as id
from o group by lote_id, obligacion_id having count(*) <> 1
union all
select 'movimiento_duplicado', movimiento_id
from m group by lote_id, movimiento_id having count(*) <> 1
union all
select 'atributo_obligacion', o.obligacion_id
from o left join c on o.contexto_key = c.contexto_key
       left join d on o.fecha_emision_key = d.fecha_key
where d.fecha_key is null or c.contexto_key is null
   or o.data_classification is distinct from 'SYNTHETIC' or o.generator_version is distinct from 'mc-eventos-v1'
   or o.total_cent <> o.total_obligacion_declarado * 100 or o.total_cent <= 0
   or o.importe_principal <= 0 or o.importe_principal > o.total_obligacion_declarado
   or o.avaluo_simulado <= 0 or o.area_m2 <= 0
   or o.plazo_dias_simulado not in (30,45,60)
   or o.anio_fiscal <> year(d.fecha_key)
   or d.fecha_key <> to_date(convert_timezone('UTC', o.fecha_emision_declarada))
   or c.zona_simulada not in ('Z1','Z2','Z3') or c.uso_predio not in ('RESIDENCIAL','COMERCIAL','MIXTO')
   or c.canal_notificacion not in ('DIGITAL','PAPEL','PRESENCIAL')
union all
select 'atributo_movimiento', m.movimiento_id
from m left join o on m.lote_id = o.lote_id and m.obligacion_id = o.obligacion_id
       left join d on m.fecha_evento_key = d.fecha_key
where o.obligacion_id is null or d.fecha_key is null
   or m.fecha_evento <= o.fecha_emision_declarada
   or d.fecha_key <> to_date(convert_timezone('UTC', m.fecha_evento))
   or m.importe_decimal * 100 <> m.importe_cent
   or m.tipo_evento is null
   or not ((m.tipo_evento = 'PAGO' and m.importe_cent > 0)
        or (m.tipo_evento = 'REVERSO' and m.importe_cent < 0)
        or (m.tipo_evento = 'ADMINISTRATIVO' and m.importe_cent = 0))
