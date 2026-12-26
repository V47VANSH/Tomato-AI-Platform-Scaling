"""Find out how much one copy of each part can do, and what runs out first.

Run:  python tests/load/run.py                      everything, about 30 minutes
      python tests/load/run.py mock-stream audit    only the tests whose name contains one of these words

It starts a separate copy of the platform with fixed limits, sends more and more load to one part at a time, and removes
the copy at the end. A complete run writes results.md, and keeps itself with every sample in runs/<commit>/. The samples
of a partial run go to raw/, which Git ignores. Close other heavy programs first.

Needs Docker and Python, and nothing installed.
"""

import base64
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
SECONDS = 10  # for each number of callers, unless a test says otherwise
WARM_UP_SECONDS = 2  # before the callers of a web address are counted

COMPOSE = [
    *("docker", "compose", "-p", PROJECT, "--env-file", str(REPOSITORY / ".env.example")),
    *("--env-file", str(REPOSITORY / "tests/test-hooks.env")),
    *("--env-file", str(REPOSITORY / "tests/pretend-login.env")),
    *("-f", str(REPOSITORY / "compose.yaml"), "-f", str(HERE / "compose.yaml")),
]

# Cores each service may use. The same numbers as in compose.yaml here.
CORES = {
    **{"gateway-alone": 2, "gateway-1": 2, "gateway-2": 2, "proxy": 2},
    **{"mock-provider": 4, "control-plane": 0.5, "postgres": 2, "redis": 1, "ingester": 1, "portal": 1},
    **{"embedder": 2, "mcp-gateway": 1},
}
CHAT = "/v1/chat/completions"
GATEWAY_TOKEN = "local-dev-only-gateway"  # the public one of .env.example
TOOL_KEY = "tmt_" + "load-test".ljust(43, "-")  # of team 1001, from database/seed.sql
BUSY_TEAM = "teams/00000000-0000-7000-8000-000000001001"  # one of the 40 with a month of data, from database/seed.sql


@dataclass
class LoadTest:
    name: str
    question: str
    service: str  # the part under test
    target: str  # an address, or a file in database/
    callers: list[int]
    user: str = ""  # for the database: who logs in
    database: str = "tomato"
    known_wait_ms: float = 0  # what the answer takes on purpose. Everything above it is delay
    model: str = "auto"
    stream: bool = True
    key: str = ""  # empty: the key of a test team
    is_console: bool = False  # the caller is somebody who has signed in to the console
    expected: str = ""  # what a good answer contains
    seconds: int = SECONDS
    question_to_model: str = "Where is my order?"  # about one person, so it never comes from the cache
    asks_once: bool = False  # each caller sends one request, for answers that take longer than a step


MOCK_WAIT_MS = 360  # 200 ms before the first word, then 8 times 20 ms
LONG_WAIT_MS = 19_980  # the same with 990 words
START_WITHIN_SECONDS = 10  # callers who ask only once: half of the 20 seconds, so that later all their streams are open

TESTS = [
    LoadTest(
        "mock-stream",
        "How many streams can the mock provider hold? The gateway can never be measured beyond this.",
        "mock-provider",
        "http://mock-provider:8900" + CHAT,
        [50, 500, 1000, 2000],  # at 4,000 it is itself late: run afe2724
        known_wait_ms=MOCK_WAIT_MS,
        model="mock-ok",
    ),
    LoadTest(
        "gateway-stream",
        "How many streams can one gateway pass on, if nothing but the hardware limits it?",
        "gateway-alone",
        "http://gateway-alone:8090" + CHAT,
        [50, 500, 1000, 2000],
        known_wait_ms=MOCK_WAIT_MS,
    ),
    LoadTest(
        "gateway-whole",
        "The same for callers who want the answer in one piece, which the gateway collects for them",
        "gateway-alone",
        "http://gateway-alone:8090" + CHAT,
        [50, 500, 1000, 2000],
        known_wait_ms=MOCK_WAIT_MS,
        stream=False,
    ),
    LoadTest(
        "two-gateways",
        "The way callers go: through the proxy, to two gateways with their normal limits, all from one team",
        "gateway-1",
        "http://proxy:8090" + CHAT,
        [50, 500, 1000, 2000],
        known_wait_ms=MOCK_WAIT_MS,
    ),
    LoadTest(
        "one-minute",
        "Our promise: 50 streams for a minute, the same way, with less than 50 ms of delay for 95 of 100",
        "gateway-1",
        "http://proxy:8090" + CHAT,
        [50],
        known_wait_ms=MOCK_WAIT_MS,
        seconds=60,
    ),
    LoadTest(
        "with-copies",
        "The same, and another model gets a copy of every request. Do the callers notice it?",
        "gateway-1",
        "http://proxy:8090" + CHAT,
        [50, 500],
        known_wait_ms=MOCK_WAIT_MS,
        model="with-copies",  # a route from database/route_with_copies.sql
        seconds=60,
    ),
    LoadTest(
        "ten-minutes",
        "Does the memory of any part grow while the load stays the same?",
        "gateway-1",
        "http://proxy:8090" + CHAT,
        [50],
        known_wait_ms=MOCK_WAIT_MS,
        seconds=600,
    ),
    LoadTest(
        "long-answers",
        "Answers of 20 seconds, 50 words a second. Do open streams fill a gateway, or new requests?",
        "gateway-alone",
        "http://gateway-alone:8090" + CHAT,
        [50, 500, 1000],
        known_wait_ms=LONG_WAIT_MS,
        model="mock-a-20-seconds",
        seconds=LONG_WAIT_MS // 1000 + START_WITHIN_SECONDS,
        asks_once=True,
    ),
    LoadTest(
        "cache-hits",
        "One question that everybody asks. The gateway has its answer already, and asks no provider",
        "gateway-alone",
        "http://gateway-alone:8090" + CHAT,
        [1, 50, 500],
        question_to_model="How do I clean the blue kettle?",
    ),
    LoadTest(
        "cache-new-questions",
        "The dearest case of the cache: every question is new but like the others, so our small models read them all",
        "embedder",
        "http://gateway-alone:8090" + CHAT,
        [1, 10, 50, 200],
        known_wait_ms=MOCK_WAIT_MS,
        question_to_model="How do I clean the kettle named NEW-WORD?",
    ),
    LoadTest(
        "tools",
        "Calls of a tool, through the proxy and the gateway for tools",
        "mcp-gateway",
        "http://proxy:8090/mcp/load-shop",
        [1, 10, 50, 200],
        key=TOOL_KEY,
        expected="was delivered",
    ),
    LoadTest(
        "settings",
        "How quickly do gateways get settings with 400 teams and 10,000 keys after a change?",
        "control-plane",
        "http://control-plane:8001/internal/settings",
        [1, 4],
        key=GATEWAY_TOKEN,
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
        "console-api",
        "How often can the numbers of a team's Overview be read, with a month of data of 40 busy teams?",
        "control-plane",
        f"http://control-plane:8000/api/{BUSY_TEAM}/overview?span=day",
        [1, 10, 50],
        is_console=True,
        expected="mock-a-ok",
    ),
    LoadTest(
        "console-api-month",
        "The slowest page: a month of all teams together",
        "control-plane",
        "http://control-plane:8000/api/platform/overview?span=month",
        [1, 10, 50],
        is_console=True,
        expected="Team 1040",
    ),
    LoadTest(
        "console-api-traces",
        "The newest errors among 200,000 requests of the last day",
        "control-plane",
        f"http://control-plane:8000/api/{BUSY_TEAM}/requests?only=errors",
        [1, 10, 50],
        is_console=True,
        expected="stream_broken",
    ),
    LoadTest(
        "console-frame",
        "The console alone, on one core: its sign-in page, for which it asks nobody",
        "portal",
        "http://portal:3000/sign-in",
        [1, 10, 50],
        expected="Password",
    ),
    LoadTest(
        "console-page",
        "A whole page of a team, as a browser gets it. For this one the console asks the control plane three times",
        "portal",
        f"http://portal:3000/{BUSY_TEAM}/overview?span=day",
        [1, 10, 50],
        is_console=True,
        expected="mock-a-ok",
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
    LoadTest(
        "add-usage",
        "Deliveries of 500 usage records to the ledger, from several ingesters at once",
        "postgres",
        "add_usage.sql",
        [1, 2, 4],
        "ingester",
    ),
    LoadTest(
        "add-traces",
        "Deliveries of 100 traces to their database",
        "postgres",
        "add_traces.sql",
        [1, 2, 4],
        "ingester",
        "tomato_telemetry",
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
    refused: int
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
    for database, file in (("tomato", "seed.sql"), ("tomato_telemetry", "seed_telemetry.sql")):
        run_sql(database, file)


def run_sql(database: str, file: str) -> None:
    psql = ["psql", "-U", "tomato", "-d", database, "-v", "ON_ERROR_STOP=1"]
    run([*COMPOSE, "exec", "-T", "postgres", *psql], (HERE / "database" / file).read_text(encoding="utf-8"))


def create_team() -> str:
    """Return the key of a test team, made as the evaluators make one."""
    wishes = '{"rpm": 1000000, "budget_inr": 1000000}'  # we measure the hardware, and not the limits of a team
    ask = ["wget", "-q", "-O", "-", "--post-data", wishes, "http://127.0.0.1:8090/api/eval/team"]
    key = str(json.loads(run([*COMPOSE, "exec", "-T", "gateway-1", *ask]))["api_key"])
    run_sql("tomato", "route_with_copies.sql")
    return key


SIGN_IN = """
import json
from urllib.request import Request, urlopen
body = json.dumps({"email": "admin@tomato.example", "password": "only-for-trying-1"}).encode()
sign_in = "http://mock-login:8901/auth/v1/token?grant_type=password"
session = urlopen(Request(sign_in, body, {"apikey": "pretend-publishable", "Content-Type": "application/json"})).read()
me = Request("http://127.0.0.1:8000/api/me", headers={"Authorization": "Bearer " + json.loads(session)["access_token"]})
urlopen(me)  # the first one to sign in gets an account as the platform's admin
print(session.decode())
"""


def sign_in() -> tuple[str, str]:
    """The login of the platform's first admin, and the cookie in which the console keeps it."""
    given = json.loads(run([*COMPOSE, "exec", "-T", "control-plane", "python", "-c", SIGN_IN]))
    session = {
        "accessToken": given["access_token"],
        "renewWith": given["refresh_token"],
        "endsAt": given["expires_at"],
    }
    cookie = base64.urlsafe_b64encode(json.dumps(session).encode()).decode().rstrip("=")
    return session["accessToken"], f"tomato-session={cookie}"


def forget_requests() -> None:
    """The mock provider remembers every request. Each step starts with an empty list, and so with the same memory."""
    address = "http://mock-provider:8900/mock/requests"
    program = f"from urllib.request import Request, urlopen; urlopen(Request('{address}', method='DELETE'))"
    run([*COMPOSE, "exec", "-T", "control-plane", "python", "-c", program])


def prepare_generator(*options: str) -> list[str]:
    """The load comes from a container of its own, so that its work is not counted as the work of the service."""
    mount = f"{HERE.as_posix()}:/load:ro"
    return ["docker", "run", "--rm", "--name", GENERATOR, "--network", f"{PROJECT}_default", "-v", mount, *options]


@dataclass
class Sent:
    """What became of the requests."""

    answered: int
    refused: int  # "too much work, come back in a second"
    failed: int
    times_ms: list[float]  # p50, p95 and p99 of those that were answered


def send_requests(test: LoadTest, callers: int, team_key: str) -> Sent:
    token, cookie = sign_in() if test.is_console else ("", "")
    is_stream = test.target.endswith(CHAT) and test.stream
    choices = {
        "ADDRESS": test.target,
        "MODEL": test.model,
        "STREAM": "true" if test.stream else "false",
        "KEY": token or test.key or team_key,
        "COOKIE": cookie,
        "EXPECTED": "[DONE]" if is_stream else test.expected,  # the last word of a stream
        "QUESTION": test.question_to_model,
        "WARM_UP_SECONDS": 0 if test.asks_once else WARM_UP_SECONDS,
        "START_WITHIN_SECONDS": START_WITHIN_SECONDS if test.asks_once else 0,
    }
    how_long = (
        ["--iterations", str(callers)] if test.asks_once else ["--duration", f"{WARM_UP_SECONDS + test.seconds}s"]
    )
    environment = [text for name, value in choices.items() for text in ("-e", f"{name}={value}")]
    k6 = [
        K6_IMAGE,
        "run",
        "--quiet",
        "--vus",
        str(callers),
        *how_long,
        "/load/request.js",
    ]
    found = json.loads(run(prepare_generator(*environment) + k6).splitlines()[-1])
    return Sent(
        found["answered"], found["refused"], found["failed"], [found["p50_ms"], found["p95_ms"], found["p99_ms"]]
    )


def send_transactions(test: LoadTest, callers: int) -> Sent:
    """The same for the database, with pgbench. It logs the time of every single transaction, and we read them all."""
    pgbench = (
        f"pgbench -n -h postgres -U {test.user} -c {callers} -j {min(callers, 8)} -T {test.seconds}"
        f" -f /load/database/{test.target} --log --log-prefix=/tmp/times {test.database} >/tmp/summary"
        " && cat /tmp/times.*"
    )
    image = run([*COMPOSE, "config", "--images", "postgres"]).split()[0]
    output = run([*prepare_generator("-e", "PGPASSWORD=local-dev-only"), image, "sh", "-c", pgbench])
    # "0 1 2345 0 1797955590 123456": caller, number, microseconds, file, time. A failure has a word as its time.
    times = [line.split()[2] for line in output.splitlines()]
    good = sorted(int(value) / 1000 for value in times if value.isdigit())
    percentiles = [good[int(len(good) * share)] for share in (0.5, 0.95, 0.99)]
    return Sent(len(good), 0, len(times) - len(good), percentiles)


def measure(test: LoadTest, callers: int, team_key: str, samples: Path) -> Step:
    containers = {service: f"{PROJECT}-{service}-1" for service in CORES} | {"generator": GENERATOR}
    with ResourceLog(containers) as log:
        if test.target.startswith("http"):
            sent = send_requests(test, callers, team_key)
        else:
            sent = send_transactions(test, callers)
    write_samples(samples / f"{test.name}-{callers}.csv", log)
    p50, p95, p99 = (value - test.known_wait_ms for value in sent.times_ms)
    return Step(
        callers=callers,
        per_second=sent.answered / test.seconds,
        p50_ms=p50,
        p95_ms=p95,
        p99_ms=p99,
        refused=sent.refused,
        failed=sent.failed,
        cpu_of_limit=log.read_cpu(test.service) / CORES[test.service],
        memory_mib=log.read_memory_peak(test.service),
        postgres_cpu_of_limit=log.read_cpu("postgres") / CORES["postgres"],
        generator_cores=log.read_cpu("generator"),
        waits=log.describe_waits(),
    )


def write_samples(file: Path, log: ResourceLog) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("w", newline="", encoding="utf-8") as file:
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
        f"| Callers | Per second | {title} | Refused | Failed | CPU, of its limit | Memory"
        " | Postgres CPU | Load tool, cores | Postgres waits for |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for step in steps:
        lines.append(
            f"| {step.callers} | {step.per_second:,.0f} | {step.p50_ms:.1f} / {step.p95_ms:.1f} / {step.p99_ms:.1f}"
            f" | {step.refused} | {step.failed} | {step.cpu_of_limit:.0%} | {step.memory_mib:.0f} MiB"
            f" | {step.postgres_cpu_of_limit:.0%}"
            f" | {step.generator_cores:.1f} | {step.waits} |"
        )
    return "\n".join(lines)


def describe_run(commit: str) -> str:
    memory = int(run(["docker", "info", "--format", "{{.MemTotal}}"])) / 1024**3
    return (
        f"Commit `{commit}` on {platform.system()} {platform.release()}, {os.cpu_count()} logical cores, Docker with"
        f" {memory:.1f} GB. Each step lasted {SECONDS} seconds,"
        " `one-minute` a minute, `long-answers` 30, `ten-minutes` ten minutes. Limits: "
        + ", ".join(f"{service} {cores} cores" for service, cores in CORES.items())
        + "."
    )


def main() -> int:
    words = sys.argv[1:]
    chosen = [test for test in TESTS if not words or any(word in test.name for word in words)]
    if not chosen:
        print("No such test. There are: " + ", ".join(test.name for test in TESTS))
        return 2

    commit = run(["git", "-C", str(REPOSITORY), "rev-parse", "--short", "HEAD"]).strip()
    is_complete = chosen == TESTS
    folder = HERE / "runs" / commit if is_complete else HERE / "raw"

    sections = []
    try:
        start_platform()
        team_key = create_team()
        for test in chosen:
            steps = []
            for callers in test.callers:
                forget_requests()
                steps.append(measure(test, callers, team_key, folder))
                time.sleep(1)
            sections.append(describe(test, steps))
            print(f"\n{sections[-1]}", flush=True)
    finally:
        subprocess.run([*COMPOSE, "down", "--volumes"], capture_output=True)

    if is_complete:
        head = "# Load test results\n\nWritten by `run.py`. What they mean: [README]"
        for file, readme in [(HERE / "results.md", "README.md"), (folder / "results.md", "../../README.md")]:
            text = "\n\n".join([f"{head}({readme}).", describe_run(commit), *sections])
            file.write_text(text + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
