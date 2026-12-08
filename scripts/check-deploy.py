"""Validate the Compose files and, when requested, the actual Nginx fragment."""

import argparse
import subprocess
import tempfile
from pathlib import Path

import yaml

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"


def check_compose(name, services):
    path = DEPLOY / name
    manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
    actual = manifest["services"]
    if set(actual) != services:
        raise ValueError(f"{name}: unexpected services {list(actual)}")
    for service in actual.values():
        if "build" in service:
            build = service["build"]
            context = (DEPLOY / build["context"]).resolve()
            if context != DEPLOY.parent or not (context / build["dockerfile"]).is_file():
                raise ValueError(f"{name}: invalid Docker build context or Dockerfile")
        for dependency in service.get("depends_on", {}):
            if dependency not in actual:
                raise ValueError(f"{name}: unknown dependency {dependency}")
    if "migrate" in actual:
        command = actual["migrate"]["command"]
        expected = "python db/migrate.py && python -m etl load --snapshot data/snapshot/2026-12-08"
        if command != ["/bin/sh", "-ec", expected]:
            raise ValueError(f"{name}: expected migration followed by snapshot load")
        for service, dependency, condition in [
            ("migrate", "db", "service_healthy"),
            ("backend", "migrate", "service_completed_successfully"),
            ("web", "backend", "service_healthy"),
        ]:
            if actual[service]["depends_on"][dependency]["condition"] != condition:
                raise ValueError(f"{name}: invalid dependency condition for {service}")
    print(f"{name}: YAML OK ({', '.join(actual)})", flush=True)


def check_nginx(binary):
    fragment = (DEPLOY / "nginx/default.conf").as_posix()
    with tempfile.TemporaryDirectory(prefix="gpdb-nginx-") as temp:
        prefix = Path(temp)
        (prefix / "logs").mkdir()
        (prefix / "temp").mkdir()  # Parent for the Windows build's HTTP temp paths.
        config = prefix / "nginx.conf"
        config.write_text(
            f'pid logs/nginx.pid;\nevents {{}}\nhttp {{ include "{fragment}"; }}\n',
            encoding="utf-8",
        )
        subprocess.run([binary, "-p", prefix.as_posix() + "/", "-c", "nginx.conf", "-t"], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nginx", metavar="EXECUTABLE", help="also run nginx -t")
    args = parser.parse_args()
    check_compose("docker-compose.dev.yml", {"db"})
    check_compose("docker-compose.yml", {"db", "migrate", "backend", "web"})
    if args.nginx:
        check_nginx(args.nginx)
