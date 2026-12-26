"""Test the tests: break the code in many small ways, and see whether a test notices each one.

Run:  python tests/mutation/run.py go         or only some folders: go chat providers
      python tests/mutation/run.py go --again report.txt    only what this earlier report says was not noticed
      python tests/mutation/run.py python     or only some files: python settings service_access
      python tests/mutation/run.py sql        needs Docker. Or only some files: sql 0007 snapshot
      python tests/mutation/run.py console    who gets into the console, and what is saved. Needs Docker as well
      python tests/mutation/run.py features   access lists, limits, tools, agents, refunds. Needs Docker as well
      python tests/mutation/run.py lua        the scripts that run inside Redis
      python tests/mutation/run.py check      one second: does every mistake of our own lists still fit into the code?

A break that no test notices "survives" and is listed. It ends with 1 if there is one that nothing here explains.
Everything happens in a temporary copy, so your own files are never broken. Needs uv and Go, and nothing installed.
"""

import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import console_faults
import feature_faults
import lua_faults
import whole_gateway
from sql_faults import FAULTS, Fault

REPOSITORY = Path(__file__).resolve().parents[2]
GREMLINS = "github.com/go-gremlins/gremlins/cmd/gremlins@v0.10.1"
COSMIC_RAY = "cosmic-ray==8.9.0"

# Folders of Go code that must be protected by the tests beside it.
GO_FOLDERS = [
    *("mockprovider", "chat", "providers", "resilience", "routing"),
    *("config", "auth", "overload", "pipeline", "api", "startup", "sealed", "shared"),
    *("guardrails", "limits", "journal", "telemetry", "records", "ingester"),
    *("anthropic", "responses", "tasks", "tools", "cache", "prompts"),
]

# Files that only connect parts and start them, or talk to a real database. The tests of the whole platform cover them,
# and those are too slow to repeat for every break.
GO_LEFT_OUT = ["gateway.go", "others.go", "run.go", "database.go"]

COMMON = "packages/common/src/tomato_common"
CONTROL_PLANE = "services/control_plane/src/control_plane"
AGENT_RUNTIME = "services/agent_runtime/src/agent_runtime"

# File  ->  the tests that must protect it. Starting and connecting code is left out: only slow tests with a real
# database reach it, and those run as they are.
PYTHON_TARGETS = {
    f"{COMMON}/redaction.py": "packages/common/tests/unit",
    f"{COMMON}/logs.py": "packages/common/tests",
    f"{COMMON}/tracing.py": "packages/common/tests/unit/test_tracing.py",
    f"{COMMON}/metrics.py": "packages/common/tests/unit/test_metrics.py",
    f"{COMMON}/web.py": "packages/common/tests",
    f"{COMMON}/ask_gateway.py": "packages/common/tests/unit/test_ask_gateway.py",
    f"{COMMON}/conversations.py": "packages/common/tests/unit/test_conversations.py",
    f"{AGENT_RUNTIME}/agents/networks.py": "services/agent_runtime/tests/unit/test_outside_addresses.py",
    f"{AGENT_RUNTIME}/customers/refunds.py": "services/agent_runtime/tests/unit/test_refunds.py",
    f"{AGENT_RUNTIME}/customers/passes.py": "services/agent_runtime/tests/unit/test_refunds.py",
    "services/eval_runner/src/eval_runner/scoring.py": "services/eval_runner/tests/unit/test_scoring.py",
    f"{CONTROL_PLANE}/clients/tool_gateway.py": "services/control_plane/tests/unit/test_tool_gateway.py",
    f"{CONTROL_PLANE}/settings.py": "services/control_plane/tests/unit",
    f"{CONTROL_PLANE}/domain/catalog.py": "services/control_plane/tests/unit/test_catalog.py",
    f"{CONTROL_PLANE}/domain/eval_team.py": "services/control_plane/tests/unit/test_eval_team.py",
    f"{CONTROL_PLANE}/domain/usage_report.py": "services/control_plane/tests/unit/test_usage_report.py",
    f"{CONTROL_PLANE}/domain/access.py": "services/control_plane/tests/unit/test_access.py",
    f"{CONTROL_PLANE}/domain/reports.py": "services/control_plane/tests/unit/test_reports.py",
    f"{CONTROL_PLANE}/domain/addresses.py": "services/control_plane/tests/unit/test_addresses.py",
    f"{CONTROL_PLANE}/domain/keys.py": "services/control_plane/tests/unit/test_keys.py",
    f"{CONTROL_PLANE}/domain/passes.py": "services/control_plane/tests/unit/test_passes.py",
    f"{CONTROL_PLANE}/domain/sealing.py": "services/control_plane/tests/unit/test_sealing.py",
    f"{CONTROL_PLANE}/domain/login_token.py": "services/control_plane/tests/unit/test_login.py",
    f"{CONTROL_PLANE}/domain/people.py": "services/control_plane/tests/unit/test_login.py",
    f"{CONTROL_PLANE}/clients/login_service.py": "services/control_plane/tests/unit/test_login_service.py",
    f"{CONTROL_PLANE}/services/login.py": "services/control_plane/tests/unit/test_login.py",
    f"{CONTROL_PLANE}/services/announcer.py": "services/control_plane/tests/unit/test_announcer.py",
    f"{CONTROL_PLANE}/api/service_access.py": "services/control_plane/tests/unit/test_service_access.py",
}

# The tests of the tables in which requests leave their records.
RECORDS = ("usage_ledger", "traces")

# Breaks that change nothing anybody could notice, each with its reason.
ACCEPTED = {
    'tracing.py:23 ReplaceComparisonOperator_NotEq_Gt: if match and match["trace_id"] > EMPTY_TRACE_ID:': (
        "no id is smaller than one of only zeros, so 'not equal' and 'greater' mean the same"
    ),
    "eval_team.py:63 ReplaceComparisonOperator_Eq_LtE: "
    'return f"{address}/{32 if ip_address(address).version <= 4 else 64}"': "there is no IP version below 4",
    "login_token.py:15 NumberReplacer: "
    "SECONDS_OF_DIFFERENCE = 11  # our clock and theirs are never exactly the same": "one second more or less",
    "login_token.py:15 NumberReplacer: "
    "SECONDS_OF_DIFFERENCE = 9  # our clock and theirs are never exactly the same": "the same",
    "keys.py:11 NumberReplacer: PER_MINUTE_OF_A_PERSON = 59": "test_snapshot.py knows the number, and needs a database",
    "keys.py:11 NumberReplacer: PER_MINUTE_OF_A_PERSON = 61": "the same",
    "people.py:12 ReplaceBinaryOperator_Sub_BitXor: "
    'LETTERS = "".join(sorted(set(string.ascii_letters) ^ set("lIoO")))': "all four are letters, so they go out too",
    "login.py:57 ReplaceComparisonOperator_Lt_NotEq: if self._read_at != self._asked_at:": (
        "we never read without asking, so it is never later"
    ),
    "login.py:57 ReplaceComparisonOperator_Lt_IsNot: if self._read_at is not self._asked_at:": "the same",
    "login_service.py:62 ReplaceComparisonOperator_Eq_GtE: if answer.status_code >= 422:": (
        "every other error was refused one line earlier"
    ),
    "login_service.py:38 ReplaceComparisonOperator_NotEq_Lt: if answer.status_code < 422:": "the same",
    "announcer.py:36 NumberReplacer: self._announced_at = 1.0": "the first look always announces",
    "announcer.py:36 NumberReplacer: self._announced_at = -1.0": "the same",
    "addresses.py:70 ReplaceComparisonOperator_Eq_LtE: "
    'if parts.scheme <= "http" and not allows_private:': "the only other one is https, and it comes later",
    "usage_report.py:52 ReplaceUnaryOperator_USub_Invert: "
    "for one in sorted(spend, key=lambda one: (~one.micro_inr, one.team)):": "~5 is -6, so the order is the same",
    "usage_report.py:72 ReplaceTrueWithFalse: "
    "widest_team, *widths = [max(len(cell) for cell in column) for column in zip(*rows, strict=False)]": (
        "all rows are made with the same number of cells"
    ),
    "usage_report.py:74 ReplaceTrueWithFalse: "
    '"  ".join([team.ljust(widest_team), '
    "*(cell.rjust(width) for cell, width in zip(numbers, widths, strict=False))])": ("the same"),
    "ask_gateway.py:32 ReplaceComparisonOperator_Eq_GtE: if attempt >= most_tries:": "no try has a higher number",
    "ask_gateway.py:32 ReplaceComparisonOperator_Eq_Is: if attempt is most_tries:": "the same for such small numbers",
    "ask_gateway.py:39 ReplaceComparisonOperator_Eq_GtE: if wait is None or attempt >= most_tries:": "the same",
    "ask_gateway.py:39 ReplaceComparisonOperator_Eq_Is: if wait is None or attempt is most_tries:": "the same",
    "ask_gateway.py:27 NumberReplacer: for attempt in range(1, most_tries + 2):": "the last try returns or raises",
    "ask_gateway.py:27 ReplaceBinaryOperator_Add_LShift: for attempt in range(1, most_tries << 1):": "the same",
    "web.py:22 NumberReplacer: IDLE_CONNECTION_SECONDS = 151": "one second more or less",
    "web.py:22 NumberReplacer: IDLE_CONNECTION_SECONDS = 149": "the same",
    "tool_gateway.py:12 NumberReplacer: "
    "LONGEST_WAIT_SECONDS = 26  # the gateway itself gives up earlier, and says why": "the same",
    "tool_gateway.py:12 NumberReplacer: "
    "LONGEST_WAIT_SECONDS = 24  # the gateway itself gives up earlier, and says why": "the same",
    "conversations.py:14 NumberReplacer: NONCE_BYTES = 13  # what the method expects": "whoever seals also opens",
    "conversations.py:14 NumberReplacer: NONCE_BYTES = 11  # what the method expects": "the same",
    "networks.py:28 ReplaceComparisonOperator_Eq_GtE: if caller.version >= 6 and caller.ipv4_mapped:": (
        "there is no IP version above 6"
    ),
    "refunds.py:64 ReplaceComparisonOperator_Eq_LtE: "
    'return f"₹{whole:,}" if rest <= 0 else f"₹{micro / MICRO:,.2f}"': "the rest of a division is never below 0",
    "scoring.py:48 ReplaceComparisonOperator_Eq_Is: "
    "return isinstance(one, bool) is isinstance(other, bool) and one == other": "there is only one True and one False",
    "LIVED CONDITIONALS_BOUNDARY stream.go openAIStream.brokenOff": "one byte more or less of 4 MB for an error",
    "LIVED CONDITIONALS_BOUNDARY sealed.go key.open": "without its 16 last bytes it is refused anyway",
    "LIVED INCREMENT_DECREMENT breaker.go Breaker.changeTo": "a round only has to differ from the one before",
    "LIVED CONDITIONALS_BOUNDARY strategy.go weighted.Order": "dividing by a weight of 0 gives infinity as well",
    "LIVED CONDITIONALS_BOUNDARY plain.go usualSign": "the sign 128 is no digit, space, dash or letter",
    "LIVED CONDITIONALS_BOUNDARY plain.go isASCII": "no text begins a sign with the byte 128",
    "LIVED CONDITIONALS_BOUNDARY work_limit.go workLimit.Validate": "one step more or less of 100,000",
    "LIVED CONDITIONALS_BOUNDARY strategy.go fastest.Order": "nobody ever draws exactly 0.05",
    "LIVED ARITHMETIC_BASE mover.go collectFor": "only more and smaller transactions without this pause",
    "LIVED CONDITIONALS_BOUNDARY mover.go Mover.next": "a billionth of a second earlier or later",
    "LIVED CONDITIONALS_BOUNDARY handover.go Journal.handOverAll": "the same, for a file of five minutes",
    "LIVED CONDITIONALS_BOUNDARY transcript.go beginningOf": "a text cut at its very end is the same text",
    "LIVED INVERT_LOGICAL conversations.go Redis.ModelOf": "only a line in the log for developers",
    "LIVED CONDITIONALS_NEGATION conversations.go Redis.ModelOf": "the same",
    "LIVED CONDITIONALS_NEGATION conversations.go Redis.Remember": "the same",
    "LIVED CONDITIONALS_BOUNDARY speeds.go Speeds.AddAtLeast": "no two times are the same to a billionth of a second",
    "LIVED ARITHMETIC_BASE cache.go UsualLongestSearch": "the tests use the constant itself, whatever it is",
    "LIVED CONDITIONALS_BOUNDARY data_levels.go DataLevel.AtLeast": "of two equal levels either one is right",
    "LIVED CONDITIONALS_BOUNDARY answer.go writeUsage": "nothing can be read from an empty text either",
    "LIVED CONDITIONALS_BOUNDARY stream.go Answer.beginItem": "without an item before it, the number is the same",
    "LIVED CONDITIONALS_BOUNDARY answer.go ReadAnswer": "an empty list or count has nothing in it to take over",
    "LIVED CONDITIONALS_BOUNDARY whole.go growingBlock.finish": "an empty text is no valid JSON either",
    "LIVED CONDITIONALS_BOUNDARY levels.go toolCall.noteLevel": "one text joined with nothing is the same text",
    "LIVED CONDITIONALS_BOUNDARY rules.go choice.request": "without settings, the same is written once more",
    "LIVED CONDITIONALS_BOUNDARY rules.go overwrite": "an empty text has no fields either",
    "LIVED CONDITIONALS_BOUNDARY outside.go limitedBody.Read": "one byte more or less of 8 MB",
    "LIVED CONDITIONALS_BOUNDARY services.go exchange.sendReply": "writing an empty text to the caller does nothing",
    "LIVED INVERT_LOGICAL levels.go Pipeline.namesOf": "startup/parts.go always gives both or none",
    "LIVED INVERT_LOGICAL restored_answer.go Hidden.RestoreAnswer": "only work: nothing in it changes",
    "LIVED CONDITIONALS_BOUNDARY restored_answer.go Hidden.RestoreAnswer": "the same",
    "LIVED INVERT_LOGICAL watched_text.go Removal.FromJSON": "the same",
    "LIVED INVERT_NEGATIVES outside.go Outside.connect": "once more would only listen again, never call a tool twice",
}

# The same in every file: such a word tells the next programmer something, and the program runs the same without it.
ONLY_FOR_READERS = re.compile(
    r"ReplaceTrueWithFalse: @dataclass\(frozen=False\)"  # nobody changes such a value
    r"|ReplaceBinaryOperator_Mul_Div: ((async )?def |/,$)"  # the last arguments must have their names, and do
    r"|RemoveDecorator: without @classmethod$"  # pydantic makes a class method of a validator by itself
)

# On a PC that is also used for other work, set both variables to 1. It takes longer and leaves memory for the rest.
COPIES_AT_ONCE = int(os.environ.get("MUTATION_COPIES", "4"))
# Workers of the Go tool in each copy. By itself it takes one for each core. Four copies then needed more memory than a
# PC with 16 GB has, and tests that could not start looked like breaks that were noticed.
GO_WORKERS = os.environ.get("MUTATION_WORKERS", "4")

# A test that could not reach the database has not noticed anything. This happens on Windows: every connection uses up a
# local port for two minutes, and after thousands of short ones there is none left.
NO_CONNECTION = re.compile(
    r"OperationalError|ConnectionError|Connection\w+Error|OSError|WinError"
)  # "[WinError 10048]"
PORTS_ARE_FREE_AFTER = 120  # seconds
ATTEMPTS = 3


def copy_repository(target: Path) -> None:
    """Copy what the tests need, without installed libraries and private files."""
    ignored = shutil.ignore_patterns(".venv", "__pycache__", ".*_cache", ".env")
    for folder in ("gateway", "platform", "contracts", "tests/datasets"):
        shutil.copytree(REPOSITORY / folder, target / folder, ignore=ignored)
    shutil.copy(REPOSITORY / "compose.yaml", target)


def use_copy(target: Path) -> dict[str, str]:
    """An environment in which Python takes our code from the copy and not from the repository."""
    sources = [target / "platform/packages/common/src", *sorted((target / "platform/services").glob("*/src"))]
    return {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(str(source) for source in sources),
        # Python keeps a compiled copy of each file, and trusts it while size and second of the file are the same. Two
        # breaks within one second would then run as one.
        "PYTHONDONTWRITEBYTECODE": "1",
        # Otherwise the mutation tool cannot read a test's output on Windows when it has a letter such as "ö".
        "PYTHONUTF8": "1",
    }


def install_python(work: Path) -> str:
    """Make a Python with the libraries of platform/uv.lock and the mutation tool. Return its full path.

    It stands in the work folder, because "uv run --with" may delete its own temporary one before we use it.
    The full path matters: on Windows a program started by Python would find another one under the name "python".
    """
    environment = work / "python"
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    uses_it = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(environment)}
    install_ours = ["uv", "sync", "--quiet", "--locked", "--all-packages", "--project", str(REPOSITORY / "platform")]
    subprocess.run(install_ours, env=uses_it, check=True)
    subprocess.run(["uv", "pip", "install", "--quiet", "--python", str(python), COSMIC_RAY], check=True)
    return python.as_posix()


def refuse_nothing(chosen: Sequence[object]) -> None:
    """A mistyped name chooses nothing, and "0 not noticed" would look like a good result."""
    if not chosen:
        raise SystemExit(f"there is nothing to break in {' '.join(sys.argv[2:])}")


def run_module(python: str, copy: Path, *command: str) -> subprocess.CompletedProcess[str]:
    """Run a Python module in the copy."""
    return subprocess.run(
        [python, "-m", *command],
        cwd=copy / "platform",
        env=use_copy(copy),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


# Go: the tool finds, breaks and reports by itself.


# A break can turn a loop into one that never ends and fills the memory. Its test program then stops here, and that
# counts as noticed. Without a limit it took 3.5 GB, and the whole run was stopped with it.
MOST_MEMORY = 2 << 30  # 2 GB, for each program. To compile the largest library takes 1.5 GB


def limit_memory() -> None:
    """Hold for all programs that we start from now on. Windows has no such limit."""
    if sys.platform != "win32":
        import resource  # noqa: PLC0415  Windows has no such module

        resource.setrlimit(resource.RLIMIT_DATA, (MOST_MEMORY, MOST_MEMORY))


def test_go(work: Path) -> list[str]:
    limit_memory()
    if sys.argv[2:3] == ["--again"]:
        found = [line.strip() for line in Path(sys.argv[3]).read_text(encoding="utf-8").splitlines()]
        return ask_whole_gateway(work, [line for line in found if line.startswith(("LIVED", "NOT COVERED"))])
    folders = sys.argv[2:] or GO_FOLDERS
    subprocess.run(["go", "install", GREMLINS], env={**os.environ, "GOBIN": str(work)}, check=True)
    tool = work / ("gremlins.exe" if os.name == "nt" else "gremlins")
    with ThreadPoolExecutor(COPIES_AT_ONCE) as pool:
        found = [
            line for lines in pool.map(lambda folder: test_go_folder(work, tool, folder), folders) for line in lines
        ]
    return ask_whole_gateway(work, found)


def ask_whole_gateway(work: Path, found: list[str]) -> list[str]:
    left_out = [f" {file} " for file in GO_LEFT_OUT]
    unexplained = [
        line
        for line in found
        if describe_go(line) not in ACCEPTED and not any(file in describe_go(line) for file in left_out)
    ]
    if not unexplained:
        return []
    copies = [work / f"whole-{number}" for number in range(min(COPIES_AT_ONCE, len(unexplained)))]
    for copy in copies:
        copy_repository(copy)
    return [describe_go(line) for line in whole_gateway.still_unnoticed(copies, unexplained)]


def test_go_folder(work: Path, tool: Path, folder: str) -> list[str]:
    copy = work / f"go-{folder}"
    copy_repository(copy)
    command = [str(tool), "unleash", "--timeout-coefficient", "10", "--workers", GO_WORKERS, f"./internal/{folder}"]
    environment = {
        **os.environ,
        # Go keeps every broken version that it has compiled: 13 GB for all folders. So each gets a cache of its own.
        "GOCACHE": str(copy / "build-cache"),
        # Go's own folder first, as "go run" does it. A stray quotation mark in PATH hides all that comes after it.
        "PATH": os.pathsep.join([str(Path(shutil.which("go") or "go").parent), os.environ["PATH"]]),
    }
    result = subprocess.run(
        command, cwd=copy / "gateway", env=environment, capture_output=True, text=True, encoding="utf-8"
    )
    shutil.rmtree(copy, ignore_errors=True)
    lines = [line.strip() for line in result.stdout.splitlines()]
    totals = [line for line in lines if line.startswith("Killed:")]
    if not totals:
        raise SystemExit(f"{folder}: the tool did not finish:\n{result.stdout}\n{result.stderr}")
    print(f"{folder}: {totals[0]}", flush=True)
    found = [line for line in lines if line.startswith(("LIVED", "NOT COVERED"))]
    for line in found:
        print(f"  {line}", flush=True)  # at once and with its place: a later folder can still stop the whole run
    return found


def describe_go(line: str) -> str:
    """Shorten "LIVED X at stream.go:9:17 [internal/chat/stream.go:Stream.read:X#1]" to "LIVED X stream.go Stream.read".

    Without line numbers, an entry of ACCEPTED stays right when the lines above it change.
    """
    found, _, place = line.partition(" at ")
    _, file, function, _ = place.replace("[", ":").rsplit(":", 3)
    return f"{found} {Path(file).name} {function}"


# Python: the tool tries one break after the other. So each file's breaks are dealt out to several copies.

BREAKS_IN_A_PART = 10


def test_python(work: Path) -> list[str]:
    python = install_python(work)
    chosen = sys.argv[2:]
    targets = [(file, tests) for file, tests in PYTHON_TARGETS.items() if not chosen or Path(file).stem in chosen]
    refuse_nothing(targets)
    survivors = []
    with ThreadPoolExecutor(COPIES_AT_ONCE) as pool:
        found = list(pool.map(lambda target: find_breaks(python, work, *target), targets))
        running = [[pool.submit(try_part, python, copy, part) for part in parts] for copy, parts in found]
        for (file, _), parts_of_file in zip(targets, running, strict=True):
            rows = [row for part in parts_of_file for row in part.result()]
            missed = [describe(file, *row) for row in rows if row[2] != "KILLED"]
            print(f"{file}: {len(rows)} breaks, {len(missed)} not noticed", flush=True)
            survivors += missed
    return survivors


def find_breaks(python: str, work: Path, file: str, tests: str) -> tuple[Path, list[list[str]]]:
    """Return a copy of the repository, and the ids of all breaks of this file in parts."""
    copy = work / "-".join(Path(file).with_suffix("").parts[-3:])  # two files have the name passes.py
    copy_repository(copy)
    settings = f"""
[cosmic-ray]
module-path = "{file}"
timeout = 60.0
excluded-modules = []
test-command = '"{python}" -m pytest -x -q -p no:cacheprovider {tests}'
[cosmic-ray.distributor]
name = "local"
"""
    (copy / "platform/mutation.toml").write_text(settings, encoding="utf-8")
    run_cosmic_ray(python, copy, "init", "mutation.toml", "session.sqlite")
    run_cosmic_ray(python, copy, "baseline", "mutation.toml")  # the tests are good without any break
    with closing(sqlite3.connect(copy / "platform/session.sqlite")) as session:
        breaks = [job for (job,) in session.execute("SELECT job_id FROM work_items")]
    parts = max(1, round(len(breaks) / BREAKS_IN_A_PART))
    return copy, [breaks[number::parts] for number in range(parts)]


def try_part(python: str, whole: Path, breaks: list[str]) -> list[tuple[str, int, str, str | None]]:
    """Try some of the breaks, in a copy of our own."""
    copy = Path(tempfile.mkdtemp(prefix=f"{whole.name}-", dir=whole.parent))
    shutil.copytree(whole, copy, dirs_exist_ok=True)
    with closing(sqlite3.connect(copy / "platform/session.sqlite")) as session:
        session.execute("CREATE TEMP TABLE ours (job_id TEXT)")
        session.executemany("INSERT INTO ours VALUES (?)", [(job,) for job in breaks])
        for table in ("mutation_specs", "work_items"):
            session.execute(f"DELETE FROM {table} WHERE job_id NOT IN (SELECT job_id FROM ours)")  # noqa: S608
        session.commit()
    run_cosmic_ray(python, copy, "exec", "mutation.toml", "session.sqlite")
    with closing(sqlite3.connect(copy / "platform/session.sqlite")) as session:
        rows = session.execute(
            """SELECT operator_name, start_pos_row, test_outcome, diff
               FROM mutation_specs JOIN work_results USING (job_id)"""
        ).fetchall()
    shutil.rmtree(copy, ignore_errors=True)
    if len(rows) != len(breaks):
        raise SystemExit(f"{whole.name}: {len(breaks)} breaks were to be tried, and {len(rows)} were")
    return rows


def run_cosmic_ray(python: str, copy: Path, *command: str) -> None:
    result = run_module(python, copy, "cosmic_ray.cli", *command)
    if result.returncode != 0:
        raise SystemExit(f"{copy.name}, {command[0]}: {result.stdout}\n{result.stderr}")


def describe(file: str, operator: str, line: int, outcome: str, diff: str | None) -> str:
    """tracing.py:34 AddNot: if not (match and ...)"""
    lines = [text for text in (diff or "").splitlines() if text[:3] not in ("+++", "---")]
    added, removed = (" / ".join(text[1:].strip() for text in lines if text.startswith(sign)) for sign in "+-")
    return f"{Path(file).name}:{line} {operator.removeprefix('core/')}: {added or f'without {removed}'}"


# SQL and the console: our own lists of mistakes. Each is tried on a real database, in a container of its own.

DATABASE_TESTS = "services/control_plane/tests/integration/database"
SQL_TESTS = (
    "row_rules",
    "team_isolation",
    "rights",
    "audit_log",
    "settings_version",
    "snapshot",
    "eval_hook",
    "migrations",
    "change_requests",
    "provider_accounts",
    *RECORDS,
)
# These compare the text of all rules before and after a migration. They see every change, also in a rule that a later
# migration has replaced. So they say nothing about whether anybody would notice the mistake.
WITHOUT_COMPARING_TEXT = "not forwards_backwards_and_forwards_again and not each_migration_can_be_taken_back_alone"

# Which tests must protect a file of the console. The files that are not here are used by every address.
EVERY_ADDRESS = ("person_access", "accounts")
CONSOLE_TESTS: dict[str, tuple[str, ...]] = {
    "services/members.py": ("members_and_roles",),
    "services/roles.py": ("members_and_roles", "platform_teams"),
    "repositories/members.py": ("members_and_roles", "every_address"),
    "repositories/roles.py": ("members_and_roles", "every_address"),
    "services/keys.py": ("console_keys",),
    "repositories/keys.py": ("console_keys", "every_address"),
    "api/keys.py": ("console_keys",),
    "services/policies.py": ("policies",),
    "repositories/policies.py": ("policies", "platform_teams", "every_address"),
    "services/routes.py": ("console_routes", "platform_teams", "provider_accounts"),
    "repositories/routes.py": ("console_routes", "provider_accounts", "every_address"),
    "services/platform_teams.py": ("platform_teams",),
    "repositories/teams.py": ("platform_teams",),
    "api/teams.py": ("platform_teams",),
    "services/change_requests.py": ("change_requests", "provider_accounts"),
    "repositories/change_requests.py": ("change_requests", "provider_accounts"),
    "api/change_requests.py": ("change_requests", "provider_accounts"),
    "services/provider_accounts.py": ("provider_accounts", "platform_teams"),
    "services/outside.py": ("provider_accounts", "tool_servers"),
    "repositories/provider_accounts.py": ("provider_accounts",),
    "api/provider_accounts.py": ("provider_accounts",),
    "api/passes.py": ("console_passes",),
    "services/gateway_settings.py": ("snapshot",),
    "repositories/snapshot.py": ("snapshot", "provider_accounts"),
    "repositories/audit_log.py": ("audit_pages", "every_address"),
    "services/audit_watch.py": ("audit_pages",),
    "repositories/reports.py": ("report_pages", "every_address"),
    "repositories/traces.py": ("report_pages", "every_address"),
    "services/reports.py": ("report_pages",),
    "api/reports.py": ("report_pages",),
    "api/problems.py": ("every_change_is_recorded", "platform_teams", "console_routes", *EVERY_ADDRESS),
}


def test_sql(work: Path) -> list[str]:
    tests = [f"{DATABASE_TESTS}/test_{name}.py" for name in SQL_TESTS]
    folder = f"{CONTROL_PLANE}/database/migrations/versions"
    return test_faults(work, "SQL", folder, [(fault, tests) for fault in FAULTS])


def test_console(work: Path) -> list[str]:
    unit = "services/control_plane/tests/integration/test_apps.py"
    pairs = []
    for fault in console_faults.FAULTS:
        names = CONSOLE_TESTS.get(fault.file, EVERY_ADDRESS)
        pairs.append((fault, [unit, *(f"{DATABASE_TESTS}/test_{name}.py" for name in names)]))
    return test_faults(work, "console", CONTROL_PLANE, pairs)


def test_features(work: Path) -> list[str]:
    pairs = [
        (fault, [*feature.unit_tests, *(f"{DATABASE_TESTS}/test_{name}.py" for name in ("row_rules", *feature.tests))])
        for feature in feature_faults.FEATURES
        for fault in feature.faults
    ]
    return test_faults(work, "features", CONTROL_PLANE, pairs)


def test_faults(work: Path, kind: str, folder: str, pairs: list[tuple[Fault, list[str]]]) -> list[str]:
    """folder: where the file names of the faults begin. Each fault comes with the tests that must notice it."""
    python = install_python(work)
    chosen = sys.argv[2:]
    pairs = [pair for pair in pairs if not chosen or any(part in pair[0].file for part in chosen)]
    refuse_nothing(pairs)
    check_unbroken(python, work / "unbroken", sorted({test for _, tests in pairs for test in tests}))
    with ThreadPoolExecutor(COPIES_AT_ONCE) as pool:
        results = pool.map(lambda one: test_fault(python, work / str(one[0]), folder, *one[1]), enumerate(pairs))
        survivors = [name for name in results if name]
    print(f"{kind}: {len(pairs)} breaks, {len(survivors)} not noticed")
    return survivors


def check_unbroken(python: str, copy: Path, tests: list[str]) -> None:
    """A test that always fails would "notice" every break, and the result would look perfect."""
    copy_repository(copy)
    with ThreadPoolExecutor(COPIES_AT_ONCE) as pool:
        for test, result in zip(tests, pool.map(lambda test: run_tests(python, copy, [test]), tests), strict=True):
            if result.returncode != 0:
                raise SystemExit(f"{test} fails without any break\n{result.stdout}\n{result.stderr}")


def run_tests(python: str, copy: Path, tests: list[str]) -> subprocess.CompletedProcess[str]:
    return run_module(python, copy, "pytest", "-x", "-q", "-p", "no:cacheprovider", "--tb=line", *tests)


def test_fault(python: str, copy: Path, folder: str, fault: Fault, tests: list[str]) -> str | None:
    """Return the name of the fault if no test noticed it."""
    copy_repository(copy)
    file = copy / "platform" / folder / fault.file
    text = file.read_text(encoding="utf-8")
    if text.count(fault.right) != 1:
        raise SystemExit(f"{fault.name}: {fault.file} no longer contains the text that should be broken")
    file.write_text(text.replace(fault.right, fault.wrong), encoding="utf-8")

    chosen = tests if Path(fault.file).name == "undo.sql" else ["-k", WITHOUT_COMPARING_TEXT, *tests]
    for _ in range(ATTEMPTS):
        result = run_tests(python, copy, chosen)
        if result.returncode == 0:
            return fault.name
        failed = [line for line in result.stdout.splitlines() if line.startswith("FAILED")]
        if not NO_CONNECTION.search(result.stdout):
            if not failed:
                break  # the tests could not even begin, and waiting does not change that
            test = failed[0].split("::")[-1].split(" - ")[0]
            print(f"noticed: {fault.name}  <-  {test}", flush=True)
            return None
        time.sleep(PORTS_ARE_FREE_AFTER)
    raise SystemExit(f"{fault.name}: the tests did not run\n{result.stdout}\n{result.stderr}")


# Lua: our own list as well. The tests need no real Redis, so one copy after the other is quick enough.


def test_lua(work: Path) -> list[str]:
    copy = work / "lua"
    copy_repository(copy)
    folder = copy / "gateway/internal/limits"
    without_mistake = run_go_tests(copy)
    if without_mistake.returncode != 0:
        raise SystemExit(f"the tests fail without any mistake\n{without_mistake.stdout}\n{without_mistake.stderr}")
    survivors = []
    for fault in lua_faults.FAULTS:
        right = (folder / fault.file).read_text(encoding="utf-8")
        if right.count(fault.right) != 1:
            raise SystemExit(f"{fault.name}: {fault.file} no longer contains the text that should be broken")
        (folder / fault.file).write_text(right.replace(fault.right, fault.wrong), encoding="utf-8", newline="\n")
        failed = re.findall(r"--- FAIL: (\w+) ", run_go_tests(copy).stdout)
        (folder / fault.file).write_text(right, encoding="utf-8", newline="\n")
        if failed:
            print(f"noticed: {fault.name}  <-  {', '.join(failed)}", flush=True)
        else:
            survivors.append(fault.name)
    print(f"Lua: {len(lua_faults.FAULTS)} breaks, {len(survivors)} not noticed")
    return survivors


def check_lists(_: Path) -> list[str]:
    """A list gets old when the code changes. Without this, only the next long run would say so, somewhere in it."""
    lists = [
        (FAULTS, f"platform/{CONTROL_PLANE}/database/migrations/versions"),
        (console_faults.FAULTS, f"platform/{CONTROL_PLANE}"),
        ([fault for one in feature_faults.FEATURES for fault in one.faults], f"platform/{CONTROL_PLANE}"),
        (lua_faults.FAULTS, "gateway/internal/limits"),
    ]
    lost = [
        f"  {fault.name} ({fault.file})"
        for faults, folder in lists
        for fault in faults
        if (REPOSITORY / folder / fault.file).read_text(encoding="utf-8").count(fault.right) != 1
    ]
    named = {*SQL_TESTS, *(name for names in CONSOLE_TESTS.values() for name in names)}
    named |= {name for feature in feature_faults.FEATURES for name in feature.tests}
    lost_tests = [
        name for name in sorted(named) if not (REPOSITORY / f"platform/{DATABASE_TESTS}/test_{name}.py").exists()
    ]
    if lost_tests:
        raise SystemExit(f"there are no such tests any more: {', '.join(lost_tests)}")
    without_effect = [
        f"  {fault.name} ({fault.file}, see {later})"
        for faults, folder in lists
        for fault in faults
        if (later := replaced_later(REPOSITORY / folder, fault))
    ]
    if without_effect:
        raise SystemExit("\n".join(["a later step replaces the function that should be broken:", *without_effect]))
    if lost:
        raise SystemExit("\n".join(["the text that should be broken is no longer there, or there twice:", *lost]))
    print(f"all {sum(len(faults) for faults, _ in lists)} planned mistakes fit into the code")
    return []


def replaced_later(folder: Path, fault: Fault) -> str | None:
    """A mistake in a function of the database does nothing if a later step of the layout replaces the function."""
    if "sql_" not in fault.file:
        return None
    file = folder / fault.file
    before = file.read_text(encoding="utf-8").partition(fault.right)[0]
    beginnings = list(re.finditer(r"CREATE (?:OR REPLACE )?FUNCTION ([\w.]+)", before))
    if not beginnings or before[beginnings[-1].start() :].count("$$") != 1:
        return None  # it is not inside a function
    creates_it = re.compile(rf"CREATE (OR REPLACE )?FUNCTION {re.escape(beginnings[-1][1])}\s*\(")
    for later in sorted(file.parents[1].glob("sql_*/*.sql")):
        is_later = (later.parent.name, later.name) > (file.parent.name, file.name) and later.name != "undo.sql"
        if is_later and creates_it.search(later.read_text(encoding="utf-8")):
            return f"{later.parent.name}/{later.name}"
    return None


def run_go_tests(copy: Path) -> subprocess.CompletedProcess[str]:
    command = ["go", "test", "./internal/limits"]
    return subprocess.run(command, cwd=copy / "gateway", capture_output=True, text=True, encoding="utf-8")


KINDS = {
    **{"go": test_go, "python": test_python, "sql": test_sql, "console": test_console, "lua": test_lua},
    **{"features": test_features, "check": check_lists},
}


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in KINDS:
        print(__doc__)
        return 2
    with tempfile.TemporaryDirectory(prefix="tomato-mutation-", ignore_cleanup_errors=True) as work:
        survivors = KINDS[sys.argv[1]](Path(work))

    unexplained = [name for name in survivors if name not in ACCEPTED and not ONLY_FOR_READERS.search(name)]
    for survivor in unexplained:
        print(f"NOT NOTICED  {survivor}")
    return 1 if unexplained else 0


if __name__ == "__main__":
    sys.exit(main())
