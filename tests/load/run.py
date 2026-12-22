"""Find out how much one copy of each part can do, and what runs out first.

Run:  python tests/load/run.py                      everything, about 7 minutes
      python tests/load/run.py mock-stream audit    only the tests whose name contains one of these words

It starts a separate copy of the platform with fixed limits, sends more and more load to one part at a time, and removes
the copy at the end. It writes results.md, and every sample to raw/. Close other heavy programs first.

Needs Docker and Python, and nothing installed.
"""

import csv
import json
import os
import platform
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from resources import ResourceLog

HERE = Path(__file__).resolve().parent
REPOSITORY = HERE.parents[1]
PROJECT = "tomato-load"
GENERATOR = "tomato-load-generator"
K6_IMAGE = "grafana/k6:2.4.0"
SECONDS = 10

COMPOSE = [
    *("docker", "compose", "-p", PROJECT, "--env-file", str(REPOSITORY / ".env.example")),
    *("-f", str(REPOSITORY / "compose.yaml"), "-f", str(HERE / "compose.yaml")),
]

# Cores each service may use. The same numbers as in compose.yaml here.
CORES = {"mock-provider": 2, "control-plane": 0.5, "postgres": 2}


@dataclass
class LoadTest:
    name: str
    question: str
    service: str  # the part under test
    target: str  # an address, or a file in database/
    callers: list[int]
    user: str = ""  # for the database: who logs in
    known_wait_ms: float = 0  # what the answer takes on purpose. Everything above it is delay


TESTS = [
    LoadTest(
        "mock-stream",
        "How many streams can the mock provider hold? The gateway can never be measured beyond this.",
        "mock-provider",
        "http://mock-provider:8900/v1/chat/completions",
        [50, 500, 1000, 2000, 4000],
        known_wait_ms=360,  # 200 ms before the first word, then 8 times 20 ms
    ),
    LoadTest(
        "control-frame",
        "What does our frame around each request cost, without any work inside?",
        "control-plane",
        "http://control-plane:8000/health",
        [1, 10, 50, 200],
    ),
    LoadTest(
        "control-database",
        "The same, with one database query inside",
        "control-plane",
        "http://control-plane:8001/ready",
        [1, 10, 50, 200],
    ),
    LoadTest(
        "team-page",
        "A team reads its own keys, chosen by the row rules",
        "postgres",
        "team_page.sql",
        [1, 8, 32, 80],
        "control_app",
    ),
    LoadTest(
        "team-page-without-rules",
        "The same page without row rules. The difference is what the second lock costs",
        "postgres",
        "team_page_without_rules.sql",
        [1, 8, 32, 80],
        "migrator",
    ),
    LoadTest(
        "key-lookup",
        "Finding one key among 10,000",
        "postgres",
        "key_lookup.sql",
        [1, 8, 32, 80],
        "control_snapshot",
    ),
    LoadTest(
        "audit-many-teams",
        "Audit entries of 400 teams at once",
        "postgres",
        "audit_many_teams.sql",
        [1, 8, 32, 80],
        "control_app",
    ),
    LoadTest(
        "audit-one-team",
        "Audit entries of a single team, which must wait for each other",
        "postgres",
        "audit_one_team.sql",
        [1, 8, 32, 80],
        "control_app",
    ),
]


@dataclass
class Step:
    """What one level of load showed."""

    callers: int
    per_second: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    failed: int
    cpu_of_limit: float
    memory_mib: float
    postgres_cpu_of_limit: float
    generator_cores: float
    waits: str


def run(command: list[str], text: str | None = None) -> str:
    result = subprocess.run(command, input=text, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise SystemExit(f"{' '.join(command[:6])} … failed:\n{result.stdout[-2000:]}\n{result.stderr[-2000:]}")
    return result.stdout


def start_platform() -> None:
    print("starting a separate copy of the platform ...", flush=True)
    run([*COMPOSE, "up", "--detach", "--wait", "--build"])
    seed = (HERE / "database/seed.sql").read_text(encoding="utf-8")
    run([*COMPOSE, "exec", "-T", "postgres", "psql", "-U", "tomato", "-d", "tomato", "-v", "ON_ERROR_STOP=1"], seed)


def prepare_generator(*options: str) -> list[str]:
    """The load comes from a container of its own, so that its work is not counted as the work of the service."""
    mount = f"{HERE.as_posix()}:/load:ro"
    return ["docker", "run", "--rm", "--name", GENERATOR, "--network", f"{PROJECT}_default", "-v", mount, *options]


def send_requests(test: LoadTest, callers: int) -> tuple[int, int, list[float]]:
    """Return how many requests were made, how many failed, and p50, p95 and p99 in milliseconds."""
    k6 = [K6_IMAGE, "run", "--quiet", "--vus", str(callers), "--duration", f"{SECONDS}s", "/load/request.js"]
    summary = json.loads(run(prepare_generator("-e", f"ADDRESS={test.target}") + k6).splitlines()[-1])
    return summary["requests"], summary["failed"], [summary["p50_ms"], summary["p95_ms"], summary["p99_ms"]]


def send_transactions(test: LoadTest, callers: int) -> tuple[int, int, list[float]]:
    """The same for the database, with pgbench. It logs the time of every single transaction, and we read them all."""
    pgbench = (
        f"pgbench -n -h postgres -U {test.user} -c {callers} -j {min(callers, 8)} -T {SECONDS}"
        f" -f /load/database/{test.target} --log --log-prefix=/tmp/times tomato >/tmp/summary && cat /tmp/times.*"
    )
    image = run([*COMPOSE, "config", "--images", "postgres"]).split()[0]
    output = run([*prepare_generator("-e", "PGPASSWORD=local-dev-only"), image, "sh", "-c", pgbench])
    # "0 1 2345 0 1797955590 123456": caller, number, microseconds, file, time. A failure has a word as its time.
    times = [line.split()[2] for line in output.splitlines()]
    good = sorted(int(value) / 1000 for value in times if value.isdigit())
    return len(times), len(times) - len(good), [good[int(len(good) * share)] for share in (0.5, 0.95, 0.99)]


def measure(test: LoadTest, callers: int) -> Step:
    send = send_requests if test.target.startswith("http") else send_transactions
    containers = {service: f"{PROJECT}-{service}-1" for service in CORES} | {"generator": GENERATOR}
    with ResourceLog(containers) as log:
        count, failed, times = send(test, callers)
    write_samples(f"{test.name}-{callers}", log)
    p50, p95, p99 = (value - test.known_wait_ms for value in times)
    return Step(
        callers=callers,
        per_second=(count - failed) / SECONDS,
        p50_ms=p50,
        p95_ms=p95,
        p99_ms=p99,
        failed=failed,
        cpu_of_limit=log.read_cpu(test.service) / CORES[test.service],
        memory_mib=log.read_memory_peak(test.service),
        postgres_cpu_of_limit=log.read_cpu("postgres") / CORES["postgres"],
        generator_cores=log.read_cpu("generator"),
        waits=log.describe_waits(),
    )


def write_samples(name: str, log: ResourceLog) -> None:
    folder = HERE / "raw"
    folder.mkdir(exist_ok=True)
    with (folder / f"{name}.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, ["time", "service", "cpu_cores", "memory_mib"])
        writer.writeheader()
        writer.writerows(log.samples)


def describe(test: LoadTest, steps: list[Step]) -> str:
    title = "Delay p50 / p95 / p99, ms" if test.known_wait_ms else "Time p50 / p95 / p99, ms"
    lines = [
        f"### {test.name}",
        "",
        f"{test.question}.".replace("?.", "?").replace("..", "."),
        "",
        f"| Callers | Per second | {title} | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores"
        " | Postgres waits for |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for step in steps:
        lines.append(
            f"| {step.callers} | {step.per_second:,.0f} | {step.p50_ms:.1f} / {step.p95_ms:.1f} / {step.p99_ms:.1f}"
            f" | {step.failed} | {step.cpu_of_limit:.0%} | {step.memory_mib:.0f} MiB | {step.postgres_cpu_of_limit:.0%}"
            f" | {step.generator_cores:.1f} | {step.waits} |"
        )
    return "\n".join(lines)


def describe_run() -> str:
    commit = run(["git", "-C", str(REPOSITORY), "rev-parse", "--short", "HEAD"]).strip()
    memory = int(run(["docker", "info", "--format", "{{.MemTotal}}"])) / 1024**3
    return (
        f"Commit `{commit}` on {platform.system()} {platform.release()}, {os.cpu_count()} logical cores, Docker with"
        f" {memory:.1f} GB. Each step lasted {SECONDS} seconds. Limits: "
        + ", ".join(f"{service} {cores} cores" for service, cores in CORES.items())
        + "."
    )


def main() -> int:
    words = sys.argv[1:]
    chosen = [test for test in TESTS if not words or any(word in test.name for word in words)]
    if not chosen:
        print("No such test. There are: " + ", ".join(test.name for test in TESTS))
        return 2

    sections = []
    try:
        start_platform()
        for test in chosen:
            steps = []
            for callers in test.callers:
                steps.append(measure(test, callers))
                time.sleep(1)
            sections.append(describe(test, steps))
            print(f"\n{sections[-1]}", flush=True)
    finally:
        subprocess.run([*COMPOSE, "down", "--volumes"], capture_output=True)

    if chosen == TESTS:
        text = (
            f"# Load test results\n\nWritten by `run.py`. What they mean: [README](README.md).\n\n{describe_run()}\n\n"
        )
        (HERE / "results.md").write_text(text + "\n\n".join(sections) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
