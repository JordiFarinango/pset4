"""Concilia TabPFN con las claves del panel aprobado, sin ajustar modelos."""
import json

import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from infra.fase33 import KEY, ROOT, save
from src.contrato_datos import file_hash, require

REFERENCES_FILE = ROOT / "config/referencias_experimentales.json"
REFERENCES = json.loads(REFERENCES_FILE.read_text(encoding="utf-8"))


def consolidate():
    approved_llm = REFERENCES["panel_llm"]
    approved_tabpfn = REFERENCES["tabpfn_completo"]
    llm = ROOT / approved_llm["ruta"]
    tabpfn = ROOT / approved_tabpfn["ruta"]
    out = ROOT / REFERENCES["consolidacion_panel"]["ruta"]
    out.mkdir(parents=True, exist_ok=True)
    panel_file = llm / "panel-congelado.json"
    for directory, expected in ((llm, approved_llm), (tabpfn, approved_tabpfn)):
        metadata = json.loads((directory / "resultado.json").read_text(encoding="utf-8"))
        require(metadata["run_id"] == expected["run_id"] and metadata["estado"] == "COMPLETO", "ESTUDIO_NO_APROBADO")
    require(file_hash(panel_file) == approved_llm["panel_sha256"], "PANEL_CONGELADO_DIVERGENTE")
    keys = ["fold", *KEY]
    cases = pd.DataFrame(json.loads(panel_file.read_text(encoding="utf-8"))["claves"])[keys]
    labelled = cases.merge(pd.read_csv(llm / "predicciones.csv")[keys + ["target"]], on=keys, validate="one_to_one")
    require(len(labelled) == 120 and labelled.groupby("fold").size().to_dict() == {2021: 40, 2022: 40, 2023: 40}, "PANEL_CARDINALIDAD")
    tab_path = tabpfn / "oof-tabpfn.csv"
    tab = labelled.merge(pd.read_csv(tab_path), on=[*keys, "target"], validate="one_to_one")
    old = pd.read_csv(llm / "panel-scores-comunes.csv")
    require(len(tab) == 120 and len(old) == 960, "PANEL_TABPFN_INCOMPLETO")
    for _, group in old.groupby("candidato"):
        matched = labelled.merge(group, on=[*keys, "target"], validate="one_to_one")
        require(len(matched) == 120, "PANEL_CONVENCIONAL_DIVERGENTE")
    combined = pd.concat([old, tab], ignore_index=True)
    combined.to_csv(out / "predicciones.csv", index=False)
    rows = [{"candidato": name, "fold": int(fold), "n": len(group), "positivas": int(group.target.sum()),
             "roc_auc": roc_auc_score(group.target, group.score), "average_precision": average_precision_score(group.target, group.score)}
            for (name, fold), group in combined.groupby(["candidato", "fold"])]
    folds = pd.DataFrame(rows)
    folds.to_csv(out / "metricas-por-fold.csv", index=False)
    summary = folds.groupby("candidato")[["roc_auc", "average_precision"]].agg(["mean", "std"])
    summary.columns = ["_".join(pair) for pair in summary.columns]
    summary.sort_values("roc_auc_mean", ascending=False).to_csv(out / "comparacion.csv")
    save(out / "resultado.json", {"id": REFERENCES["consolidacion_panel"]["id"], "llm_run_id": approved_llm["run_id"],
         "tabpfn_run_id": approved_tabpfn["run_id"], "panel_sha256": file_hash(panel_file), "oof_tabpfn_sha256": file_hash(tab_path),
         "claves": len(tab), "scores": len(combined), "folds": [2021, 2022, 2023], "ajustes_nuevos": 0})
    print(summary.loc["tabpfn_v2"].to_json())


if __name__ == "__main__":
    consolidate()
