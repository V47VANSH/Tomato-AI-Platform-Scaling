"""Run the tests and keep their complete output here, so that anybody can check what our claims rest on.

Run:  python tests/results/record.py                 everything, more than an hour
      python tests/results/record.py go contract     only these

Each run writes one text file, and summary.md is made new from all of them. The contract, browser, chaos and privacy
tests need the running platform (tests/chaos/README.md), the first two also with the pretend login. The tests of the
console need "npm ci" in portal/ before. Load tests keep their own results in tests/load/runs.
"""

import os
import platform
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPOSITORY = HERE.parents[1]
UV = ["uv", "run", "--no-project", "--python", "3.13", "--with-requirements"]
PYTEST_OPTIONS = ["-v", "-p", "no:cacheprovider"]
NPM = "npm.cmd" if os.name == "nt" else "npm"


@dataclass
class Check:
    question: str
    command: list[str]
    passed: str  # what one passed test looks like in the output
    folder: str = "."
    not_passed: str = ""  # only if "passed" counts everything: what has to be taken away


CHECKS = {
    "go": Check(
        "Do the gateway and the mock provider do what they should, also when many requests come at once?",
        [
            *("docker", "run", "--rm", "-w", "/src/gateway"),
            *("-e", "GOFLAGS"),  # as it is set outside: "-p=2" tests two packages at once, for a PC with little memory
            *("-v", f"{REPOSITORY.as_posix()}/gateway:/src/gateway:ro"),
            *("-v", f"{REPOSITORY.as_posix()}/contracts:/src/contracts:ro"),
            *("-v", f"{REPOSITORY.as_posix()}/tests/datasets:/src/tests/datasets:ro"),
            *("-v", "tomato-go-cache:/root/.cache", "-v", "tomato-go-modules:/go/pkg/mod"),
            *("golang:1.27.5-bookworm", "go", "test", "-race", "-v", "-count=1", "./internal/...", "./tests/..."),
        ],
        r"^\s*--- PASS",  # "    --- PASS: TestX/some_case (0.00s)"
    ),
    "python": Check(
        "Do the control plane and its database do what they should?",
        ["uv", "run", "pytest", *PYTEST_OPTIONS],
        r" PASSED ",  # "test_keys.py::test_x PASSED   [ 10%]"
        "platform",
    ),
    "console": Check(
        "Do the parts of the console do what they should, each one alone?",
        [NPM, "test", "--", "--reporter=verbose"],
        r"^\s*✓ ",  # "✓ src/words/money.test.ts > rupees 1ms"
        "portal",
    ),
    "browser": Check(
        "Can people do their work in the console, in a real browser and with the whole platform behind it?",
        [NPM, "run", "test:browser"],
        r"^\s*✓ ",  # "✓  1 [Chromium] › e2e/sign-in.spec.ts:5:1 › somebody signs in (1.2s)"
        "portal",
    ),
    "contract": Check(
        "Does OpenAI's own library work through the proxy and both gateways?",
        [*UV, "tests/contract/requirements.txt", "pytest", "tests/contract"]
        + ["--tool-model", "mock-a-tool-call", "--mock", "http://127.0.0.1:8900"]
        + ["--embedding-model", "mock-a-embedding", "--moderation-model", "mock-a-moderation", *PYTEST_OPTIONS],
        r" PASSED ",
    ),
    "chaos": Check(
        "Do callers still get answers while one service after the other is stopped?",
        [*UV, "tests/chaos/requirements.txt", "pytest", "tests/chaos", *PYTEST_OPTIONS],
        r" PASSED ",
    ),
    "privacy": Check(
        "Is a customer's personal data anywhere in the platform after their request?",
        [*UV, "tests/privacy/requirements.txt", "pytest", "tests/privacy", *PYTEST_OPTIONS],
        r" PASSED ",
    ),
    "mutation-go": Check(
        "Do the tests notice small mistakes in the Go code?",
        [sys.executable, "tests/mutation/run.py", "go"],
        r"Killed: (\d+)",  # "chat: Killed: 39, Lived: 0, Not covered: 0"
    ),
    "mutation-python": Check(
        "The same for the rules in Python",
        [sys.executable, "tests/mutation/run.py", "python"],
        r": (\d+) breaks",  # "src/x.py: 51 breaks, 1 not noticed"
        not_passed=r"(\d+) not noticed$",
    ),
    "mutation-sql": Check(
        "The same for the rules inside the database",
        [sys.executable, "tests/mutation/run.py", "sql"],
        r"^noticed:",  # "noticed: a rule is missing  <-  test_x"
    ),
    "mutation-console": Check(
        "The same for the code behind the console: who gets in, and what is saved",
        [sys.executable, "tests/mutation/run.py", "console"],
        r"^noticed:",
    ),
    "mutation-features": Check(
        "The same for access lists, limits, tools, agents, prompts and refunds",
        [sys.executable, "tests/mutation/run.py", "features"],
        r"^noticed:",
    ),
    "mutation-lua": Check(
        "The same for the scripts in Redis that count requests and money",
        [sys.executable, "tests/mutation/run.py", "lua"],
        r"^noticed:",
    ),
}


def record(name: str, commit: str) -> bool:
    check = CHECKS[name]
    print(f"{name} ...", flush=True)
    begin = time.monotonic()
    result = subprocess.run(
        check.command,
        cwd=REPOSITORY / check.folder,
        env={**os.environ, "PYTHONUTF8": "1", "NO_COLOR": "1"},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    seconds = time.monotonic() - begin
    head = (
        f"Question: {check.question}\n"
        f"Command: {' '.join(check.command)}\n"
        f"Commit: {commit}\n"
        f"Computer: {platform.system()} {platform.release()}, {os.cpu_count()} logical cores\n"
        f"Took: {seconds:.0f} seconds\n"
        f"Exit code: {result.returncode}\n"
        f"Passed: {count(result.stdout, check.passed) - count(result.stdout, check.not_passed)}\n"
    )
    text = hide_this_computer(f"{head}\n{result.stdout}")
    (HERE / f"{name}.txt").write_text(text, encoding="utf-8", newline="\n")
    print(f"{name}: exit code {result.returncode} after {seconds:.0f} seconds", flush=True)
    return result.returncode == 0


def count(output: str, pattern: str) -> int:
    """Count the matches. If the pattern has a number in brackets, add up the numbers instead."""
    found = re.findall(pattern, output, re.MULTILINE) if pattern else []
    return sum(int(match) if match.isdigit() else 1 for match in found)


def hide_this_computer(text: str) -> str:
    """Replace the folders of whoever ran the tests. They contain a person's name, and mean nothing to others."""
    for folder, name in [(REPOSITORY, "<repository>"), (Path.home(), "<home>")]:
        # "C:\Users\x", "C:/Users/x", "C:\\Users\\x" and "/c/Users/x", in capitals or not
        parts = [re.escape(part) for part in folder.parts[1:]]
        drive = re.escape(folder.drive.rstrip(":"))
        start = rf"(?:{drive}:|/{drive})" if drive else ""
        whole = start + r"[\\/]+" + r"[\\/]+".join(parts)
        text = re.sub(whole, name, text, flags=re.IGNORECASE)
    return "\n".join(line.rstrip() for line in text.splitlines()) + "\n"


def write_summary() -> None:
    lines = [
        "# Results of the tests",
        "",
        "Written by `record.py`. What the tests do: [testing](../README.md).",
        "Load tests: [runs](../load/runs/README.md).",
        "",
        "| Question | Passed | Result | Seconds | Commit | Complete output |",
        "|---|---|---|---|---|---|",
    ]
    for name in CHECKS:
        file = HERE / f"{name}.txt"
        if file.exists():
            head = file.read_text(encoding="utf-8").split("\n\n")[0]
            facts = dict(line.split(": ", 1) for line in head.splitlines())
            result = "good" if facts["Exit code"] == "0" else "**failed**"
            lines.append(
                f"| {facts['Question']} | {facts['Passed']} | {result} | {facts['Took'].split()[0]}"
                f" | `{facts['Commit']}` | [{file.name}]({file.name}) |"
            )
    (HERE / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def describe_commit() -> str:
    def git(*command: str) -> str:
        result = subprocess.run(["git", "-C", str(REPOSITORY), *command], capture_output=True, text=True, check=True)
        return result.stdout.strip()

    # The results themselves may differ from the commit, everything else may not.
    changed = git("status", "--porcelain", "--", ".", ":!tests/results")
    return git("rev-parse", "--short", "HEAD") + (" with changes" if changed else "")


def main() -> int:
    names = sys.argv[1:] or list(CHECKS)
    if unknown := [name for name in names if name not in CHECKS]:
        print(f"Not known: {', '.join(unknown)}. There are: {', '.join(CHECKS)}")
        return 2
    commit = describe_commit()
    are_good = [record(name, commit) for name in names]
    write_summary()
    return 0 if all(are_good) else 1


if __name__ == "__main__":
    sys.exit(main())
