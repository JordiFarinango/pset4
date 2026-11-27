"""Arranque consolidado, con opción segura para conservar los proyectos existentes."""
import argparse
import os
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
GROUPS=[
    ("pset4-synthetic",None,["postgres","bridge","spark","kestra"],{}),
    ("pset4-tracking","tracking",["mlflow","api"],{}),
    ("pset4-simulacion","produccion",["produccion-lotes"],
     {"bridge_control":"pset4-synthetic_bridge_control","default":"pset4-tracking_default"}),
    ("pset4-monitoreo","monitoreo",["monitoreo-worker","tablero"],{"bridge_control":"pset4-synthetic_bridge_control"}),
    ("pset4-reentreno","reentrenamiento",["reentreno"],
     {"bridge_control":"pset4-synthetic_bridge_control","default":"pset4-tracking_default"}),
]


def command(env,*parts,check=True):
    return subprocess.run(["docker","compose",*parts],env=env,cwd=ROOT,text=True,
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=check,timeout=300)


def environment():
    env=os.environ.copy()
    runtime=ROOT/".runtime"
    if (runtime/"docker-client").is_dir():
        env.setdefault("DOCKER_CONFIG",str(runtime/"docker-client"))
    if os.name=="nt" and env.get("LOCALAPPDATA"):
        external=Path(env["LOCALAPPDATA"])/"pset4-synthetic-secrets"
        for key,name in (("PSET4_POSTGRES_ENV","postgres.env"),("PSET4_KESTRA_ENV","kestra.env"),
                         ("PSET4_SNOWFLAKE_DIR","snowflake")):
            if (external/name).exists():
                env.setdefault(key,str(external/name))
    current=subprocess.run(["docker","port","pset4-tracking-api-1","8000/tcp"],env=env,cwd=ROOT,
                           text=True,capture_output=True,timeout=10)
    if current.returncode==0 and current.stdout.strip():
        env.setdefault("PSET4_API_PORT",current.stdout.splitlines()[0].rsplit(":",1)[-1])
    env.setdefault("PSET4_ENABLE_SNOWFLAKE","0")
    env.setdefault("PSET4_PERSISTIR_SNOWFLAKE","1")
    sha=runtime/"fase_4_4/sha.txt"
    if sha.is_file():
        env.setdefault("PSET4_REENTRENO_GIT_SHA",sha.read_text(encoding="utf8").strip())
    return env


def preserve(env,validate_only):
    scratch=ROOT/".runtime/fase_4_5/compose"
    scratch.mkdir(parents=True,exist_ok=True)
    for project,profile,services,external in GROUPS:
        files=["-f","docker-compose.yml"]
        if external:
            path=scratch/(project+".yml")
            path.write_bytes(("networks:\n"+"".join(
                f"  {key}: !override {{name: '{name}', external: true}}\n" for key,name in external.items())).encode())
            files.extend(["-f",str(path)])
        args=[*files,"-p",project]
        if profile:
            args.extend(["--profile",profile])
        command(env,*args,"config","--quiet")
        if not validate_only:
            # Los proyectos originales conservan sus volúmenes, redes y contenedores.
            result=command(env,*args,"up","-d","--no-deps","--no-recreate","--no-build","--wait",*services)
            if result.stderr:
                print(result.stderr.strip())
        print(project,", ".join(services),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validar",action="store_true")
    args=parser.parse_args()
    env=environment()
    command(env,"--profile","plataforma","config","--quiet")
    preserve(env,args.validar)


if __name__=="__main__":
    main()
