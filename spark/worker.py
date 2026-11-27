from pathlib import Path
from tempfile import TemporaryDirectory

from infra.exchange import GOLD, SPARK_OUT, atomic_json, digest_file, location, read_json
from infra.runner import RunnerError, run_process, serve


def spark_command(gold, target, expected_rows):
    return [
        "/opt/spark/bin/spark-submit", "--master", "local[1]", "--driver-memory", "512m",
        "--conf", "spark.executor.memory=512m",
        "--conf", "spark.driver.extraJavaOptions=-XX:ActiveProcessorCount=1 -XX:+UseSerialGC",
        "--conf", "spark.ui.enabled=false",
        "--conf", "spark.sql.session.timeZone=UTC",
        "--conf", "spark.sql.parquet.outputTimestampType=TIMESTAMP_MICROS",
        "--conf", "spark.sql.ansi.enabled=true",
        "--conf", "spark.sql.shuffle.partitions=1",
        "--conf", "spark.sql.adaptive.enabled=false",
        "--conf", "spark.sql.autoBroadcastJoinThreshold=-1",
        "/app/spark/build_obt_pset4.py", str(gold), str(target), str(expected_rows),
    ]


def build(execution, year, mode):
    if mode != "cargar":
        raise RunnerError("SPARK_REQUIERE_GOLD_CONFIRMADO")
    input_dir = location(GOLD, execution, year)
    if not (input_dir / "gold.json").is_file():
        raise RunnerError("SIN_RECIBO_GOLD")
    gold = read_json(input_dir / "gold.json")
    if gold["ejecucion"] != execution or gold["cohorte"] != year or gold["filas_obligaciones"] != 2000:
        raise RunnerError("RECIBO_GOLD_INVALIDO")
    for artifact in ("obligaciones", "movimientos"):
        if digest_file(input_dir / (artifact + ".parquet")) != gold["archivos"][artifact]:
            raise RunnerError("HUELLA_PARQUET_GOLD")
    output_dir = location(SPARK_OUT, execution, year)
    output_dir.mkdir(parents=True, exist_ok=True)
    evidence = output_dir / "evidencia"
    evidence.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=output_dir) as work:
        target = Path(work) / "job"
        result = run_process(spark_command(input_dir, target, gold["filas_obligaciones"]), 240,
                             log=evidence / "spark.log")
        files = list(target.glob("part-*.parquet"))
        metrics_path = target / "_pset4_metrics.json"
        if result or len(files) != 1 or not metrics_path.is_file():
            raise RunnerError("SPARK_JOB_FALLIDO")
        metrics = read_json(metrics_path)
        output = output_dir / "obt.parquet"
        files[0].replace(output)
    atomic_json(evidence / "spark_metrics.json", {**metrics, "parquet_bytes": output.stat().st_size})
    receipt = {**gold, "archivo_obt": digest_file(output)}
    atomic_json(output_dir / "spark.json", receipt)
    return {"particion": gold["particion"], "sha256_parquet": receipt["archivo_obt"],
            "filas_obt": gold["filas_obligaciones"], "metricas": metrics}


if __name__ == "__main__":
    serve({"/spark": build})
