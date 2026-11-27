"""Diagramas finales y gráfico reproducible desde el recibo de simulación."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
import pandas as pd

DOCS=Path("docs")
PRIVATE=DOCS/"evidencia/fase_4_5"
INK="#15283d"
TEAL="#136d70"
PALE="#edf7f6"
BLUE="#ebf1fa"


def canvas(height):
    fig,ax=plt.subplots(figsize=(13,height),layout="constrained",facecolor="white")
    ax.set(xlim=(0,13),ylim=(0,height))
    ax.axis("off")
    return fig,ax


def box(ax,x,y,w,h,label,fill=PALE):
    ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle="round,pad=0.035,rounding_size=.12",
                 fc=fill,ec="#a9c4d0",lw=1.15))
    ax.text(x+w/2,y+h/2,label,ha="center",va="center",fontsize=11,color=INK)


def arrow(ax,x,y,u,v):
    ax.annotate("",xy=(u,v),xytext=(x,y),arrowprops={"arrowstyle":"-|>","color":TEAL,"lw":1.5,
                                              "shrinkA":4,"shrinkB":5})


def architecture():
    fig,ax=canvas(5.2)
    ax.text(.3,4.85,"De la emisión a una decisión auditable",fontsize=19,color=INK,fontweight="bold")
    for x,w,s in ((.35,2.1,"Fuente sintética\nobligaciones y pagos"),(2.95,2.1,"Kestra + Bridge\nRAW y ledger"),
                  (5.55,2.1,"dbt / Snowflake\nBronze, Silver, Gold"),(8.15,2.1,"Spark / OBT\n1 fila por obligación"),
                  (10.75,1.9,"MLflow\nversión y run")):
        box(ax,x,3.42,w,.92,s)
    for x,u in ((2.45,2.95),(5.05,5.55),(7.65,8.15),(10.25,10.75)):
        arrow(ax,x,3.88,u,3.88)
    for x,w,s in ((.35,2.1,"Revisión humana\npromoción o rechazo"),(2.95,2.1,"Reentrenamiento\nsolo etiquetas maduras"),
                  (5.55,2.1,"Streamlit, métricas\ny alertas"),(8.15,2.1,"Snowflake\npredicción + etiqueta D+91"),
                  (10.75,1.9,"API / batch\nscore y decisión")):
        box(ax,x,1.68,w,.92,s,BLUE)
    for x,u in ((2.95,2.45),(5.55,5.05),(8.15,7.65),(10.75,10.25)):
        arrow(ax,x,2.14,u,2.14)
    arrow(ax,11.7,3.42,11.7,2.60)
    ax.text(.35,.95,"Clave de obligación · lote · versión · run ID · snapshot OBT · Query IDs · huellas del ledger",
            fontsize=11,color=TEAL,fontweight="bold")
    ax.text(.35,.42,"El cupo se fija antes de revelar etiquetas. El prototipo no ejecuta contactos municipales.",fontsize=10,color="#415569")
    fig.savefig(DOCS/"arquitectura.png",dpi=160)
    plt.close(fig)


def dimensional():
    fig,ax=canvas(5.2)
    ax.text(.3,4.83,"Modelo dimensional y grano publicado",fontsize=19,color=INK,fontweight="bold")
    box(ax,.45,3.45,3.25,1,"DIM_FECHA\nPK FECHA_KEY\n2.425 fechas")
    box(ax,4.87,3.45,3.25,1,"DIM_CONTEXTO_SINTETICO\nPK CONTEXTO_KEY\n36 combinaciones")
    box(ax,9.27,3.45,3.25,1,"OBT_PREDIAL\nClave (LOTE, OBLIGACIÓN)\n12.000 filas · 20 campos",BLUE)
    box(ax,2.15,1.12,3.65,1.30,"FCT_OBLIGACIONES\nClave (LOTE, OBLIGACIÓN)\nFK emisión y contexto · 12.000 filas",BLUE)
    box(ax,7.18,1.12,3.65,1.30,"FCT_MOVIMIENTOS\nClave (LOTE, MOVIMIENTO)\nFK evento y obligación · 18.988 filas",BLUE)
    arrow(ax,1.6,3.45,3.0,2.42)
    arrow(ax,5.6,3.45,4.7,2.42)
    ax.annotate("",xy=(8.5,2.43),xytext=(2.60,3.42),
                arrowprops={"arrowstyle":"-|>","connectionstyle":"arc3,rad=.18","color":TEAL,"lw":1.5})
    arrow(ax,5.8,1.77,7.18,1.77)
    arrow(ax,10.5,2.44,10.8,3.45)
    ax.annotate("", xy=(9.27,3.71), xytext=(5.75,2.28),
                arrowprops={"arrowstyle":"-|>","connectionstyle":"arc3,rad=-.20","color":TEAL,"lw":1.5})
    ax.text(6.5,1.98,"1 a n",ha="center",color=TEAL,fontsize=10)
    ax.text(.45,.53,"Fecha actúa en dos roles. Los hechos se concilian por clave antes de materializar la OBT.",fontsize=11,color=INK)
    fig.savefig(DOCS/"modelo_dimensional.png",dpi=160)
    plt.close(fig)


def business():
    source=pd.read_csv(DOCS/"evidencia/fase_4_2/utilidad-semanal.csv")
    subset=source[source.cupo_pct.eq(10)].copy()
    data=subset.pivot(index="semana_utc",columns="estrategia",values="costo_simulado")
    fig,(ax, later)=plt.subplots(1, 2, figsize=(10,3.5), layout="constrained",
                                  gridspec_kw={"width_ratios": (3, 1.35)})
    for key,label,color in (("champion","Modelo v1",TEAL),("regla_academica","Regla académica","#a6512f"),
                            ("sin_recordatorios","Sin actuar","#61768e")):
        ax.plot(range(1,len(data)+1),data[key],marker="o",label=label,color=color)
    ax.set(xlabel="Lote semanal de 2027",ylabel="Costo por obligación",xticks=range(1,9))
    ax.grid(axis="y",alpha=.22)
    ax.legend(frameon=False,ncols=2,fontsize=8)
    cycle=pd.read_csv(DOCS/"reentrenamientos.csv").iloc[0]
    points=[cycle["costo_champion"],cycle["costo_challenger"]]
    later.scatter([0,1],points,s=78,c=[TEAL,"#a6512f"],zorder=3)
    for index,value in enumerate(points):
        later.annotate(f"{value:.3f}",(index,value), xytext=(0,9), textcoords="offset points", ha="center", fontsize=9)
    later.set(title="Calendario: v3 rechazado",xlabel="Hold-out 2029-t2",xticks=[0,1],xticklabels=["Champion v1","Challenger v3"])
    later.set(xlim=(-.45,1.45),ylim=(min(points)-.025,max(points)+.030))
    later.grid(axis="y",alpha=.22)
    fig.savefig(PRIVATE/"costo-por-lote.png",dpi=160)
    data.to_csv(PRIVATE/"costos-documento.csv")
    plt.close(fig)


if __name__=="__main__":
    PRIVATE.mkdir(parents=True,exist_ok=True)
    architecture()
    dimensional()
    business()
