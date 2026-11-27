with event_summary as (
    select o.LOTE_ID, o.OBLIGACION_ID,
           coalesce(sum(case when to_date(m.FECHA_EVENTO) <= date_add(to_date(o.FECHA_EMISION_DECLARADA), 90)
                                  and to_date(m.FECHA_EVENTO) <= obs.CIERRE
                             then m.IMPORTE_CENT else 0 end), 0) as PAGADO_90_CENT,
           count(m.MOVIMIENTO_ID) as N_MOVIMIENTOS
    from gold_obligaciones o
    cross join observacion obs
    left join gold_movimientos m
           on o.LOTE_ID = m.LOTE_ID and o.OBLIGACION_ID = m.OBLIGACION_ID
    group by o.LOTE_ID, o.OBLIGACION_ID
), balances as (
    select o.*, s.PAGADO_90_CENT,
           o.TOTAL_CENT - s.PAGADO_90_CENT as SALDO_90_CENT,
           date_add(to_date(o.FECHA_EMISION_DECLARADA), 91) as LABEL_AVAILABLE_AT,
           s.N_MOVIMIENTOS
    from gold_obligaciones o
    join event_summary s on o.LOTE_ID = s.LOTE_ID and o.OBLIGACION_ID = s.OBLIGACION_ID
)
select b.LOTE_ID, b.OBLIGACION_ID, b.ANIO_FISCAL, b.FECHA_EMISION_DECLARADA, b.TOTAL_CENT,
       b.IMPORTE_PRINCIPAL, b.TOTAL_OBLIGACION_DECLARADO, b.AVALUO_SIMULADO, b.AREA_M2,
       b.ZONA_SIMULADA, b.USO_PREDIO, b.CANAL_NOTIFICACION, b.PLAZO_DIAS_SIMULADO,
       b.DATA_CLASSIFICATION, b.GENERATOR_VERSION, b.PAGADO_90_CENT, b.SALDO_90_CENT,
       b.LABEL_AVAILABLE_AT,
       case when b.LABEL_AVAILABLE_AT > obs.CIERRE then null
            when b.SALDO_90_CENT > 0 then 1 else 0 end as TARGET_NO_PAGADA_90D,
       b.N_MOVIMIENTOS
from balances b cross join observacion obs
