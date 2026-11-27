"""Streamlit de solo lectura sobre las tablas académicas de Snowflake."""
import pandas as pd
import streamlit as st

from monitoreo.snow import SCHEMA,connect,stored


st.set_page_config(page_title="Monitoreo | PSet #4",layout="wide",initial_sidebar_state="expanded")


@st.cache_data(ttl=60,show_spinner="Consultando Snowflake…")
def read_live():
    audit=[]
    with connect("fase43-tablero",audit) as cur:
        metrics,alerts=stored(cur,"monitoreo-v1")
    return metrics,list(alerts.values()),[entry["query_id"] for entry in audit][-2:]


st.title("Monitoreo de producción sintética")
if st.sidebar.button("Actualizar desde Snowflake"):
    read_live.clear()

try:
    monitor, alerts, qids=read_live()
except Exception:
    st.error("La consulta a Snowflake falló. Vuelve a actualizar cuando la conexión esté disponible.")
    st.stop()
if not monitor:
    st.info("El flujo de monitoreo todavía no ha publicado lotes.")
    st.stop()

st.sidebar.header("Vista por lote")
lot=st.sidebar.selectbox("Lote",sorted(monitor),index=len(monitor)-1)
st.sidebar.caption(f"{SCHEMA} · Snowflake")
row=monitor[lot]["datos"]
a,b,c,d=st.columns(4)
a.metric("Obligaciones",row["sistema"]["filas"])
b.metric("ROC-AUC",f'{row["modelo"]["roc_auc"]:.3f}' if row["modelo"]["roc_auc"] is not None else "—")
c.metric("Costo al 10 %",f'{row["negocio"]["champion"]["costo"]:.3f}',delta=f'{row["diagnostico"]["brecha_costo"]:+.3f} vs. regla',
         delta_color="inverse")
d.metric("Alertas del lote",sum(x["lote"]==lot for x in alerts))
st.caption(f"Champion v{row['modelo']['version']} · {row['linaje']['ledger']['madurez']['corte']} · ejecución {monitor[lot]['ejecucion']}")

system,model,business,data,events=st.tabs(["Sistema","Modelo","Negocio","Datos y deriva","Alertas y seguimiento"])
with system:
    m=row["sistema"]
    st.dataframe(pd.DataFrame([m["inferencia_batch"],m["kestra_http_tarea"]],index=["Inferencia batch","Tarea HTTP Kestra"]))
    st.caption("Los tiempos de Kestra incluyen transporte, procesamiento y un posible retry. Cada lote tiene una sola medición de cómputo batch.")
    st.dataframe(pd.DataFrame([m["puntuar_http"]],index=["/puntuar"]))
    st.info("/predecir no recibió solicitudes atribuibles a estos lotes. Sus percentiles y errores no están disponibles por lote.")
with model:
    scores=row["modelo"]["score_hist"]
    st.bar_chart(pd.DataFrame({"Probabilidades":scores["conteos"]},
                            index=[f"{lo:g}–{hi:g}" for lo,hi in zip(scores["bordes"][:-1],scores["bordes"][1:],strict=True)]))
    all_scores=pd.DataFrame({k:{"ROC-AUC":v["datos"]["modelo"]["roc_auc"],"Media CV":v["datos"]["modelo"]["cv_media"]}
                             for k,v in monitor.items()}).T
    st.line_chart(all_scores)
    st.write("IC95 % de ROC-AUC",row["modelo"]["roc_auc_ic95"])
    st.metric("Decisiones individuales de revisión",row["modelo"]["recomendaciones_individuales"])
with business:
    st.dataframe(pd.DataFrame.from_dict(row["negocio"],orient="index").round(4))
    st.line_chart(pd.DataFrame({k:{strategy:values["costo"] for strategy,values in v["datos"]["negocio"].items()}
                               for k,v in monitor.items()}).T)
with data:
    detail=pd.DataFrame.from_dict(row["datos"],orient="index")
    st.dataframe(detail[["psi","metodo","estadistico","p_holm","faltantes","fuera_contrato",
                         "fuera_rango_entrenamiento","categorias_desconocidas","senal"]].round(5))
    st.write(row["diagnostico"]["datos"].replace("_"," ").capitalize())
with events:
    chosen=[a for a in alerts if a["lote"]==lot]
    if chosen:
        st.dataframe(pd.DataFrame(chosen)[["codigo","severidad","metrica","ventana","destinatario","accion"]])
    else:
        st.info("Este lote no tiene alertas publicadas.")
    st.subheader("Revisión para un futuro reentrenamiento")
    st.metric("Lotes consecutivos con pérdida confirmada",row["diagnostico"]["racha_desempeno"])
    st.write("Elegible para revisión", "Sí" if row["diagnostico"]["reentrenamiento_elegible"] else "No")
    st.checkbox("Marcar lote para seguimiento en esta sesión",key=f"mark_{lot}")
    st.text_input("Nota de seguimiento en esta sesión",key=f"note_{lot}")
st.caption(f"Consultas Snowflake · {' · '.join(qids)}")

@st.cache_data(ttl=60,show_spinner="Consultando el historial de reentrenamiento…")
def read_retraining():
    import json
    audit=[]
    with connect("fase44-tablero",audit) as cur:
        cur.execute(
            "SELECT ETAPA,DATOS FROM PSET4_SINTETICO.REENTRENO_ACADEMICO.EVENTOS "
            "WHERE CICLO='reentreno-v1-2028-2029' ORDER BY CREADO_UTC")
        events={stage:json.loads(data) for stage,data in cur.fetchall()}
    return events,audit[-1]["query_id"]


with st.expander("Historial real de reentrenamientos",expanded=True):
    try:
        history,retrain_query=read_retraining()
    except Exception:
        st.warning("El historial académico de reentrenamiento no está disponible.")
    else:
        if not history:
            st.info("Aún no hay eventos registrados.")
        if "escenario" in history:
            watch=pd.DataFrame(history["escenario"]["lotes"])
            st.dataframe(watch[["lote","n","auc","costo_champion","costo_regla","brecha","activado"]].round(5))
        if "comparacion" in history:
            comp=history["comparacion"]
            decision=history.get("decision",{})
            st.metric("Estado",decision.get("estado",comp["estado"]))
            st.caption(f"Lote {comp['lote']} · v{comp['champion_version']} frente a v{comp['challenger_version']} · {comp['run_id']}")
            st.dataframe(pd.DataFrame({name:comp[name] for name in ("champion","challenger","regla")}).T.round(5))
            st.write("Criterios de promoción",comp["criterios"])
            if decision:
                st.write("Motivo registrado",decision["motivo"])
        st.caption(f"Consulta de reentrenamiento en Snowflake · {retrain_query}")
