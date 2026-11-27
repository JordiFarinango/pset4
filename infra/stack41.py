"""Arranca los dos proyectos Compose existentes sin migrar sus volúmenes."""
import argparse
from infra.compose_local import ROOT, compose


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snowflake", action="store_true")
    args = parser.parse_args()
    (ROOT / ".runtime/fase_4_1/control").mkdir(parents=True, exist_ok=True)
    tracking = ["-f", "docker-compose.mlflow.yml", "-f", "docker-compose.api.yml"]
    if args.snowflake:
        tracking += ["-f", "docker-compose.api-snowflake.yml"]
    compose("config", "--quiet")
    compose(*tracking, "config", "--quiet")
    compose("up", "-d", "--no-recreate", "--wait")
    compose(*tracking, "up", "-d", "--no-recreate", "--wait", "mlflow")
    compose(*tracking, "up", "-d", "--no-deps", "--wait", "api")


if __name__ == "__main__":
    main()
