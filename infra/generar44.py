"""Congela cuatro lotes de ajuste maduros y un hold-out separado y cifrado."""
from datetime import date,timedelta
from hashlib import sha256
import json
import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import pandas as pd

from src.api41 import serializar
from src.pipeline import emission_features
from src.sinteticos import TARGET,configuration,generate,validate

PLAN=Path("config/reentrenamiento_fase_4_4.json")
MON=Path("config/monitoreo_fase_4_3.json")
OUT=Path(".runtime/fase_4_4")
PHASE43=Path("docs/evidencia/fase_4_3")
REFERENCE=Path(".runtime/fase_4_3")


def digest(data):
    return sha256(data).hexdigest()


def dump(path,obj):
    with path.open("xb") as file:
        file.write(serializar(obj).encode())


def main():
    plan=json.loads(PLAN.read_text(encoding="utf8"))
    for name in ("datos","custodia","estado"):
        (OUT/name).mkdir(parents=True,exist_ok=True)
    public=OUT/"datos"
    escrow=OUT/"custodia"
    assert not list(public.iterdir()) and not list(escrow.iterdir())
    config=configuration()
    config.update(seed=plan["seed"],years=plan["years"],observation_end=plan["observation_end"],per_year=plan["per_year"])
    assert config["version"]==plan["generator"]
    config["assumptions"].update(plan["drift"])
    raw,events,complete=generate(config)
    assert validate(raw,events,complete,config)["integrity_passed"]
    hist=pd.read_parquet("docs/evidencia/fase_3_1/obt-snowflake.parquet",columns=["OBLIGACION_ID"])
    independent=pd.read_parquet("docs/evidencia/fase_3_5/emision-reservada.parquet",columns=["OBLIGACION_ID"])
    production=pd.read_csv("docs/predicciones.csv",usecols=["obligacion"])
    disjoint=set(hist.OBLIGACION_ID)|set(independent.OBLIGACION_ID)|set(production.obligacion)
    target=complete.set_index("OBLIGACION_ID")
    dates=raw.FECHA_EMISION_DECLARADA.dt.date
    batches={}

    def select(lot,start,end,cut,n):
        data=raw[dates.ge(date.fromisoformat(start)) & dates.lt(date.fromisoformat(end))]
        data=data.sort_values("OBLIGACION_ID").head(n)
        assert len(data)==n
        keys=set(data.OBLIGACION_ID)
        assert not keys&disjoint
        disjoint.update(keys)
        y=target.loc[data.OBLIGACION_ID]
        assert y.LABEL_AVAILABLE_AT.dt.date.le(date.fromisoformat(cut)).all()
        x=json.loads(emission_features(data).to_json(orient="records",double_precision=15))
        records=[{"lote":lot,"obligacion":src.OBLIGACION_ID,"emision":src.FECHA_EMISION_DECLARADA.date().isoformat(),
                  "disponible":label.LABEL_AVAILABLE_AT.date().isoformat(),
                  "importe":src.TOTAL_OBLIGACION_DECLARADO,"features":features,"target":int(getattr(label,TARGET))}
                 for src,label,features in zip(data.itertuples(),y.itertuples(),x,strict=True)]
        assert all(date.fromisoformat(a["disponible"])==date.fromisoformat(a["emision"])+timedelta(days=91) for a in records)
        batches[lot]={"inicio":start,"fin_exclusivo":end,"corte_maduro":cut,"filas":n,
                      "huella":digest(serializar(records).encode())}
        return records

    fit=[]
    for lot,start,end,mature in plan["training"]:
        fit.extend(select(lot,start,end,mature,plan["rows_per_training_lot"]))
    assert all(a["disponible"]<=plan["fit_cut"] for a in fit)
    dump(public/"ajuste.json",fit)
    spec=plan["evaluation"]
    test=select(spec["lot"],spec["start"],spec["end"],spec["mature"],spec["rows"])
    key=AESGCM.generate_key(bit_length=256)
    nonce=os.urandom(12)
    sealed=nonce+AESGCM(key).encrypt(nonce,serializar(test).encode(),plan["id"].encode())
    with (escrow/"evaluacion.key").open("xb") as stream:
        stream.write(key)
    with (escrow/"evaluacion.enc").open("xb") as stream:
        stream.write(sealed)
    # Solo las características de emisión del hold-out quedan visibles antes del ajuste.
    dump(public/"emision_holdout.json",[{k:v for k,v in row.items() if k not in ("target","disponible")} for row in test])
    meta={"protocolo_sha256":digest(PLAN.read_bytes()),"politica_monitoreo_sha256":digest(MON.read_bytes()),
         "ajuste_sha256":digest((public/"ajuste.json").read_bytes()),"holdout_emision_sha256":digest((public/"emision_holdout.json").read_bytes()),
         "holdout_cifrado_sha256":digest(sealed),"lotes":batches,"generador":config,
         "generador_sha256":digest(Path("src/sinteticos.py").read_bytes()),
         "referencia_sha256":digest((REFERENCE/"desarrollo.parquet").read_bytes()),"novedad_claves_verificada":True,
         "previos_sha256":{name:digest(Path("docs",name).read_bytes()) for name in ("predicciones.csv","monitoreo.csv","alertas.csv","corridas.csv")}}
    dump(public/"manifiesto.json",meta)
    print("Congelados",len(fit),"casos maduros y",len(test),"en reserva cifrada.")


if __name__=="__main__":
    main()
