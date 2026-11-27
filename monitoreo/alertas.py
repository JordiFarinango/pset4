"""Reglas congeladas de alerta y elegibilidad. Las alertas se persisten en un buzón académico."""
from src.comparacion import BUSINESS


def assess(metrics,policy,previous_streak):
    lot=metrics["lote"]
    recipients=policy["recipients"]
    model=metrics["modelo"]
    system=metrics["sistema"]
    business=metrics["negocio"]
    alerts=[]

    def send(code, metric, value, threshold, severity, role, action, window="un lote maduro"):
        alerts.append({"lote":lot,"codigo":code,"metrica":metric,"valor":value,"umbral":threshold,
                       "ventana":window,"severidad":severity,"destinatario":recipients[role],"accion":action,
                       "reentrenamiento_ejecutado":False})

    quality=0
    features=[]
    for name,row in sorted(metrics["datos"].items()):
        quality+=row["fuera_contrato"]+row["categorias_desconocidas"]
        if row["senal"]:
            features.append(name)
            send("DERIVA_"+name,"PSI y p de Holm",{"psi":row["psi"],"p_holm":row["p_holm"]},
                 {"psi_min":policy["psi"]["alarm"],"p_holm_menor":policy["tests"]["alpha"]},
                 "aviso","data","Investigar distribución y estacionalidad en las próximas ventanas")
    if quality:
        send("CONTRATO_DATOS","incidencias de dominio",quality,">0","alta","data","Revisar fuente y bloquear casos inválidos")
    http=system["puntuar_http"]
    op=policy["operations"]
    if http["5xx_controlados"]:
        send("FALLO_CONTROLADO","5xx inducidos",http["5xx_controlados"],">0","info","operations","Conservar evidencia del retry")
    if http["5xx_no_controlados"]>=op["unexpected_http_5xx"] or http["4xx"]>=op["http_4xx"]:
        send("ERRORES_HTTP_BATCH","HTTP 4xx y 5xx no inducidos",http,op,"alta","operations","Revisar logs y reconciliar ledger")
    latency=system["inferencia_batch"]
    if latency["n"]>=op["min_timings"] and latency["p95_ms"]>op["batch_p95_ms"]:
        send("LATENCIA_BATCH","p95 batch (ms)",latency["p95_ms"],op["batch_p95_ms"],"aviso","operations","Revisar capacidad del batch")
    threshold=policy["business"]["cost_gap"]
    gap=business["champion"]["costo"]-business[BUSINESS]["costo"]
    impact=gap>=threshold or model["bajo_cv_confirmado"]
    if gap>=threshold:
        send("COSTO_SOBRE_REGLA","costo champion menos regla",gap,threshold,"aviso","model","Revisar priorización y errores por segmento")
    if model["bajo_cv_confirmado"]:
        send("AUC_BAJO_CV","extremo superior IC95% de AUC",model["roc_auc_ic95"][1],model["cv_piso"],
             "aviso","model","Revisar etiquetas, cohorte y desempeño")
    streak=previous_streak+1 if model["bajo_cv_confirmado"] and gap>=threshold else 0
    eligible=streak>=policy["retrain"]["consecutive"]
    if eligible:
        send("REVISAR_REENTRENAMIENTO","lotes consecutivos con pérdida confirmada",streak,policy["retrain"]["consecutive"],
             "alta","model","Abrir revisión humana para el siguiente hito","lotes maduros consecutivos")
    metrics["diagnostico"]={"features_senal":features,
        "datos":"deriva_con_impacto_observado" if features and impact else ("deriva_sin_impacto_observado" if features else "sin_senal_confirmada"),
        "impacto_observado":impact,"posible_conceptual":eligible,"brecha_costo":gap,
        "racha_desempeno":streak,"reentrenamiento_elegible":eligible,"reentrenamiento_ejecutado":False}
    return alerts,streak
