"""Check that on a server every service starts again after a crash, that no log can fill the disk, and that the page
"System health" can reach every part it asks.

Nothing has to run for it:  python scripts/check_server.py
"""

import json
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

REPOSITORY = Path(__file__).resolve().parent.parent
ENDS_BY_ITSELF = ["prepare-database"]


def read_services():
    """Return the services as Docker Compose sees them when it has put both files together."""
    files = ["-f", "compose.yaml", "-f", "infra/server/compose.yaml"]
    command = ["docker", "compose", "--env-file", ".env.example", *files, "config", "--format", "json"]
    result = subprocess.run(command, cwd=REPOSITORY, check=True, stdout=subprocess.PIPE, text=True)
    return json.loads(result.stdout)["services"]


def find_problems(name, service):
    problems = []
    wanted = None if name in ENDS_BY_ITSELF else "unless-stopped"
    restart = service.get("restart")
    if restart != wanted:
        problems.append(f"{name}: restart is {restart}, and should be {wanted}")

    log_options = service.get("logging", {}).get("options", {})
    if "max-size" not in log_options or "max-file" not in log_options:
        problems.append(f"{name}: its log has no limit")
    return problems


def find_unreachable_parts(services):
    """The control plane asks every part how it is. It needs a network that both are in."""
    asks = services["control-plane"]
    problems = []
    for part in asks["environment"]["TOMATO_PARTS"].split(","):
        name, address = part.strip().split("=", 1)
        service = services[urlsplit(address).hostname]
        if not asks["networks"].keys() & service["networks"].keys():
            problems.append(f"{name}: the control plane has no network with it, so the health page says that it is away")
    return problems


def main():
    services = read_services()
    problems = []
    for name, service in services.items():
        problems += find_problems(name, service)
    problems += find_unreachable_parts(services)

    for problem in problems:
        print("WRONG ", problem)
    if problems:
        print("Repair it in compose.yaml or infra/server/compose.yaml.")
        sys.exit(1)
    print(f"ok     {len(services)} services: they start again, their logs have a limit, and the health page reaches all parts")


if __name__ == "__main__":
    main()
