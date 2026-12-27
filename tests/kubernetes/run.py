"""Does the platform grow and shrink by itself in Kubernetes, without losing an answer, a limit or a rupee?

Run:  python tests/kubernetes/run.py            about 15 minutes
      python tests/kubernetes/run.py --keep     leaves the cluster there, to look around

It makes a cluster on this computer with kind, starts everything from infra/kubernetes/local, and sends a wave of
callers: 50, then 1,000, then 50 again. Every few seconds it writes down how many gateways there are. While copies come
and go it also checks that a limit is exact. At the end it compares the ledger with the answers that callers got.

Needs Docker, kind and kubectl. Close other heavy programs first: everything shares the cores of this computer.
"""

import csv
import json
import platform
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPOSITORY = HERE.parents[1]
CLUSTER = "tomato-test"
THIS_COMPUTER = "linux/arm64" if platform.machine() in ("arm64", "aarch64") else "linux/amd64"
METRICS = "https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.9.2/components.yaml"
K6_IMAGE = "grafana/k6:2.4.0"
OURS = [
    *("gateway", "mcp-gateway", "ingester", "mock-provider"),
    *("control-plane", "agent-runtime", "eval-runner", "embedder", "portal"),
]
OTHERS = ["pgvector/pgvector:1.0.0-pg17-bookworm", "redis:8.6-alpine", "caddy:2.11.9-alpine", K6_IMAGE]

STAGES = [(40, 50), (20, 500), (70, 500), (20, 1000), (100, 1000), (10, 50), (140, 50)]  # seconds, callers at their end
TEAMS = 5  # one team alone may only have 300 answers in progress at each gateway
MOCK_WAIT_MS = 360  # what an answer takes on purpose. Everything above it is delay
# When a limit is tried, in seconds: before, while copies are added, with the most of them, and while they leave.
CHECKS_AT = [15, 75, 165, 275]
LIMIT = 100  # requests a minute

ASK_FOR_A_TEAM = """
import json, sys
from urllib.request import Request, urlopen
wish = json.dumps({"rpm": int(sys.argv[1]), "budget_inr": 1000000}).encode()
request = Request("http://proxy:8090/api/eval/team", wish, {"Content-Type": "application/json"})
print(json.load(urlopen(request))["api_key"])
"""
# Three times as many requests as the limit allows, at once, through the proxy and so to all gateways that there are.
TRY_THE_LIMIT = """
import json, sys
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import Request, urlopen
body = json.dumps({"model": "auto", "messages": [{"role": "user", "content": "Where is my order?"}]}).encode()
def ask(_):
    headers = {"Authorization": "Bearer " + sys.argv[1], "Content-Type": "application/json"}
    asked = Request("http://proxy:8090/v1/chat/completions", body, headers)
    try:
        return urlopen(asked, timeout=60).status
    except HTTPError as error:
        return error.code
with ThreadPoolExecutor(40) as pool:
    found = list(pool.map(ask, range(3 * int(sys.argv[2]))))
print(json.dumps({str(status): found.count(status) for status in sorted(set(found))}))
"""


def run(*command: str, text: str | None = None) -> str:
    result = subprocess.run(command, input=text, capture_output=True, text=True, encoding="utf-8", cwd=REPOSITORY)
    if result.returncode != 0:
        raise SystemExit(f"{' '.join(command[:8])} … failed:\n{result.stdout[-2000:]}\n{result.stderr[-3000:]}")
    return result.stdout


def kubectl(*words: str, text: str | None = None) -> str:
    return run("kubectl", "--context", f"kind-{CLUSTER}", "-n", "tomato", *words, text=text)


def in_control_plane(program: str, *words: str) -> str:
    return kubectl("exec", "deploy/control-plane", "--", "python", "-c", program, *words).strip()


def start_cluster() -> None:
    print("building our images ...", flush=True)
    run("docker", "compose", "--env-file", ".env.example", "build")
    for name in OURS:
        run("docker", "tag", f"tomato/{name}", f"tomato/{name}:local")
    for image in OTHERS:
        if subprocess.run(["docker", "image", "inspect", image], capture_output=True).returncode != 0:
            run("docker", "pull", image)
    print("making a cluster ...", flush=True)
    run("kind", "create", "cluster", "--name", CLUSTER, "--wait", "120s")
    # In two steps, because Docker keeps only the part of a public image that is for this computer, and "kind load
    # docker-image" asks for all parts.
    images = [*[f"tomato/{name}:local" for name in OURS], *OTHERS]
    with tempfile.TemporaryDirectory() as folder:
        archive = str(Path(folder) / "images.tar")
        run("docker", "save", "--platform", THIS_COMPUTER, "--output", archive, *images)
        run("kind", "load", "image-archive", "--name", CLUSTER, archive)


def start_platform() -> None:
    print("starting the platform ...", flush=True)
    run("kubectl", "--context", f"kind-{CLUSTER}", "apply", "-f", METRICS)
    # kind signs the certificates of its machines itself, and the metrics server would not believe them.
    place = "/spec/template/spec/containers/0/args/-"
    more = json.dumps([{"op": "add", "path": place, "value": "--kubelet-insecure-tls"}])
    metrics = ["-n", "kube-system", "patch", "deployment", "metrics-server", "--type=json", "-p", more]
    run("kubectl", "--context", f"kind-{CLUSTER}", *metrics)

    run("kubectl", "--context", f"kind-{CLUSTER}", "apply", "-f", "infra/kubernetes/base/namespace.yaml")
    kubectl("create", "secret", "generic", "tomato", "--from-env-file=.env.example")
    kubectl("create", "configmap", "postgres-first-setup", "--from-file=infra/postgres/init.sql")
    kubectl("apply", "-k", "infra/kubernetes/local")
    kubectl("wait", "--for=condition=complete", "job/prepare-database", "--timeout=300s")
    for kind in ("deployment", "statefulset"):
        for name in kubectl("get", kind, "-o", "name").split():
            kubectl("rollout", "status", name, "--timeout=300s")
    # The autoscaler can only work when it knows how busy the gateways are.
    wait_until("the autoscaler measures", lambda: read_autoscaler()["cpu_percent"] is not None, 180)


def wait_until(what: str, is_true: Callable[[], bool], seconds: int) -> None:
    end = time.monotonic() + seconds
    while not is_true():
        if time.monotonic() > end:
            raise SystemExit(f"after {seconds} seconds still not: {what}")
        time.sleep(3)


def read_autoscaler() -> dict[str, int | None]:
    status = json.loads(kubectl("get", "hpa", "gateway", "-o", "json"))["status"]
    pods = json.loads(kubectl("get", "pods", "-l", "app=gateway", "-o", "json"))["items"]
    ready = [
        pod
        for pod in pods
        if "deletionTimestamp" not in pod["metadata"]
        and any(one["type"] == "Ready" and one["status"] == "True" for one in pod["status"].get("conditions", []))
    ]
    # Before the first measurement there is an entry without anything in it.
    metrics = [one["resource"]["current"] for one in status.get("currentMetrics") or [] if "resource" in one]
    measured = [one.get("averageUtilization") for one in metrics]
    busy = measured[0] if measured else None
    return {"wanted": status.get("desiredReplicas", 0), "ready": len(ready), "cpu_percent": busy}


class Watch(threading.Thread):
    """Writes down every few seconds how many gateways there are."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.begin = time.monotonic()
        self.samples: list[dict[str, int | None]] = []
        self.is_over = threading.Event()

    def run(self) -> None:
        while not self.is_over.wait(4):
            self.samples.append({"second": round(time.monotonic() - self.begin), **read_autoscaler()})


def callers_at(second: float) -> int:
    """How many callers there are, from the plan of the stages."""
    before = STAGES[0][1]
    for seconds, callers in STAGES:
        if second <= seconds:
            return round(before + (callers - before) * second / seconds)
        second, before = second - seconds, callers
    return 0


def send_the_wave(keys: list[str]) -> str:
    kubectl("create", "configmap", "waves", f"--from-file={HERE / 'waves.js'}")
    container = {
        "name": "k6",
        "image": K6_IMAGE,
        "args": ["run", "--quiet", "/load/waves.js"],
        "env": [{"name": "STAGES", "value": json.dumps(STAGES)}, {"name": "KEYS", "value": " ".join(keys)}],
        "volumeMounts": [{"name": "load", "mountPath": "/load"}],
    }
    pod = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {"name": "callers", "labels": {"app": "callers"}},
        "spec": {
            "restartPolicy": "Never",
            "containers": [container],
            "volumes": [{"name": "load", "configMap": {"name": "waves"}}],
        },
    }
    kubectl("apply", "-f", "-", text=json.dumps(pod))
    kubectl("wait", "--for=condition=Ready", "pod/callers", "--timeout=60s")
    return "callers"


def try_limits(begin: float) -> list[dict[str, object]]:
    found = []
    for second in CHECKS_AT:
        key = in_control_plane(ASK_FOR_A_TEAM, str(LIMIT))
        time.sleep(max(0, begin + second - time.monotonic()))
        copies = read_autoscaler()["ready"]
        answers = json.loads(in_control_plane(TRY_THE_LIMIT, key, str(LIMIT)))
        found.append({"second": second, "gateways": copies, "answers": answers})
        print("limit", found[-1], flush=True)
    return found


def count_ledger() -> int:
    ask = ["psql", "-U", "tomato", "-d", "tomato", "-tAc", "SELECT count(*) FROM billing.usage_ledger"]
    return int(kubectl("exec", "postgres-0", "--", *ask))


def count_restarts() -> dict[str, int]:
    pods = json.loads(kubectl("get", "pods", "-o", "json"))["items"]
    return {
        pod["metadata"]["name"]: sum(one["restartCount"] for one in pod["status"].get("containerStatuses", []))
        for pod in pods
    }


def measure() -> dict[str, object]:
    keys = [in_control_plane(ASK_FOR_A_TEAM, "1000000") for _ in range(TEAMS)]
    time.sleep(3)  # the gateways learn about new teams
    before, restarts_before = count_ledger(), count_restarts()
    pod = send_the_wave(keys)
    watch = Watch()
    watch.start()
    print("sending", STAGES, flush=True)
    limits = try_limits(watch.begin)
    kubectl("wait", "--for=jsonpath={.status.phase}=Succeeded", f"pod/{pod}", "--timeout=600s")
    lines = kubectl("logs", pod).splitlines()
    summary = json.loads(next(line for line in lines if line.startswith("SUMMARY ")).removeprefix("SUMMARY "))
    problems = [line for line in lines if "status " in line][:20]
    wait_until("only two gateways again", lambda: read_autoscaler()["ready"] == 2, 240)
    watch.is_over.set()
    watch.join()

    answers = summary["totals"]["answered"] + sum(one["answers"].get("200", 0) for one in limits)
    try:
        wait_until("the ledger has every answer", lambda: count_ledger() - before >= answers, 240)
    except SystemExit as late:
        print(late)
    restarts = {name: count - restarts_before.get(name, 0) for name, count in count_restarts().items()}
    return {
        "samples": watch.samples,
        "windows": summary["windows"],
        "totals": summary["totals"],
        "problems": problems,
        "limits": limits,
        "answers": answers,
        "ledger": count_ledger() - before,
        "restarts": {name: count for name, count in restarts.items() if count},
    }


def judge(found: dict[str, object]) -> list[tuple[str, bool, str]]:
    ready = [sample["ready"] for sample in found["samples"]]
    exact = [one["answers"].get("200", 0) for one in found["limits"]]
    failed, answered = found["totals"]["failed"], found["totals"]["answered"]
    rows, answers = found["ledger"], found["answers"]
    return [
        ("Copies are added when callers come", max(ready) > 2, f"from 2 to {max(ready)}"),
        ("Copies leave when callers have gone", ready[-1] == 2, f"{ready[-1]} at the end"),
        ("No answer was lost or cut off", failed == 0, f"{failed} of {answered:,}"),
        (f"A limit of {LIMIT} a minute is exact, whatever the number of copies", set(exact) == {LIMIT}, f"{exact}"),
        ("The ledger has every answer exactly once", rows == answers, f"{rows:,} rows for {answers:,} answers"),
        ("No service had to start again", not found["restarts"], str(found["restarts"] or "none")),
    ]


def write(found: dict[str, object], results: list[tuple[str, bool, str]]) -> Path:
    commit = run("git", "rev-parse", "--short", "HEAD").strip()
    folder = HERE / "runs" / commit
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "gateways.csv").open("w", newline="", encoding="utf-8") as file:
        rows = csv.DictWriter(file, ["second", "callers", "wanted", "ready", "cpu_percent"])
        rows.writeheader()
        for sample in found["samples"]:
            rows.writerow({**sample, "callers": callers_at(sample["second"])})
    windows = [one for one in found["windows"] if one["answered"] or one["refused"] or one["failed"]]
    with (folder / "answers.csv").open("w", newline="", encoding="utf-8") as file:
        rows = csv.DictWriter(file, ["second", "answered", "refused", "failed", "delay_p50_ms", "delay_p95_ms"])
        rows.writeheader()
        for one in windows:
            delays = {f"delay_{name}_ms": round(max(0, one[f"{name}_ms"] - MOCK_WAIT_MS), 1) for name in ("p50", "p95")}
            rows.writerow({**{name: one[name] for name in ("second", "answered", "refused", "failed")}, **delays})
    lines = [
        "# The platform grows and shrinks in Kubernetes",
        "",
        f"Written by `tests/kubernetes/run.py`. Commit `{commit}`, one computer, {platform.system()}.",
        "",
        "| What must hold | Result | Measured |",
        "|---|---|---|",
        *[f"| {what} | {'yes' if is_true else '**NO**'} | {measured} |" for what, is_true, measured in results],
        "",
        f'Refused with "come back in a second": {found["totals"]["refused"]:,}. Samples: `*.csv`.',
        "",
        "| Limit tried at second | Gateways then | Answers by status |",
        "|---|---|---|",
        *[f"| {one['second']} | {one['gateways']} | {one['answers']} |" for one in found["limits"]],
    ]
    if found["problems"]:
        lines += ["", "What went wrong, the first of them:", "", "```", *found["problems"], "```"]
    (folder / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return folder


def main() -> int:
    try:
        start_cluster()
        start_platform()
        found = measure()
        results = judge(found)
        folder = write(found, results)
        print((folder / "results.md").read_text(encoding="utf-8"))
        return 0 if all(is_true for _, is_true, _ in results) else 1
    finally:
        if "--keep" not in sys.argv:
            subprocess.run(["kind", "delete", "cluster", "--name", CLUSTER], capture_output=True)


if __name__ == "__main__":
    sys.exit(main())
