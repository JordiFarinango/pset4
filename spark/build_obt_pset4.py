"""Job local de Spark. Recibe Parquet Gold validados y escribe un Parquet OBT."""
from datetime import date
import json
from pathlib import Path
import sys
from time import monotonic

from pyspark.sql import SparkSession, functions as F

ROOT = Path(__file__).resolve().parents[1]


def main(gold, output, expected_rows):
    started = monotonic()
    contract = json.loads((ROOT / "config/contrato_v1.json").read_text(encoding="utf-8"))
    closure = date.fromisoformat(
        json.loads((ROOT / "config/generacion_v1.json").read_text(encoding="utf-8"))["observation_end"])
    spark = SparkSession.builder.appName("pset4-obt").getOrCreate()
    try:
        for name in ("obligaciones", "movimientos"):
            frame = spark.read.parquet(str(gold / (name + ".parquet")))
            types = [(field, contract["types"][kind]["spark"]) for field, kind, _ in contract[name]]
            if frame.dtypes != types:
                raise ValueError("ESQUEMA_GOLD")
            frame.createOrReplaceTempView("gold_" + name)
        spark.createDataFrame([(closure,)], ["CIERRE"]).createOrReplaceTempView("observacion")
        result = spark.sql((ROOT / "spark/obt.sql").read_text(encoding="utf-8"))
        fields = contract["obligaciones"] + contract["obt_derivadas"]
        if result.columns != [name for name, _, _ in fields]:
            raise ValueError("COLUMNAS_OBT")
        result = result.select(*(F.col(name).cast(contract["types"][kind]["spark"]).alias(name)
                                 for name, kind, _ in fields))
        summary = result.agg(
            F.count("*"),
            F.countDistinct(*contract["keys"]["obt"]),
            F.count(F.when((F.col("SALDO_90_CENT") < 0) | (F.col("PAGADO_90_CENT") < 0), 1)),
        ).first()
        if tuple(summary) != (expected_rows, expected_rows, 0):
            raise ValueError("GRANO_O_SALDO_OBT")
        result.coalesce(1).write.mode("errorifexists").option("compression", "uncompressed").parquet(str(output))
        metrics = {
            "aplicacion": spark.sparkContext.applicationId,
            "spark": spark.version,
            "filas": summary[0],
            "claves_distintas": summary[1],
            "saldos_invalidos": summary[2],
            "columnas": len(result.columns),
            "duracion_segundos": round(monotonic() - started, 3),
        }
        (output / "_pset4_metrics.json").write_text(json.dumps(metrics), encoding="utf-8")
    finally:
        spark.stop()


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]))
