"""A second look at the breaks that the tests beside the code did not notice: do the tests of the whole gateway?

The Go tool runs only the tests in the folder of the code. How the steps of a request work together is tested in
gateway/tests/gateway, with real requests, and those of a tool call at the door for tools. One round of them takes most
of a minute, so only survivors get one.
"""

import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# What the Go tool writes in the place of what it finds.
OTHERS = {
    "CONDITIONALS_NEGATION": {"==": "!=", "!=": "==", "<=": ">", ">=": "<", "<": ">=", ">": "<="},
    "CONDITIONALS_BOUNDARY": {"<=": "<", ">=": ">", "<": "<=", ">": ">="},
    "INVERT_LOGICAL": {"&&": "||", "||": "&&"},
    "ARITHMETIC_BASE": {"+": "-", "-": "+", "*": "/", "/": "*", "%": "*"},
    "INVERT_NEGATIVES": {"-": "+"},
    "INVERT_ASSIGNMENTS": {"+=": "-=", "-=": "+=", "*=": "/=", "/=": "*="},
    "REMOVE_SELF_ASSIGNMENTS": {"+=": "=", "-=": "=", "*=": "=", "/=": "=", "|=": "=", "&=": "="},
    "INCREMENT_DECREMENT": {"++": "--", "--": "++"},
}
PLACE = re.compile(r"^(?:LIVED|NOT COVERED) (\w+) at [^:]+:(\d+):(\d+) \[([^:]+):")
TESTS = ("./internal/tools", "./internal/api", "./tests/gateway")
TAKES_LONG = "TestRequestsLeaveNothingBehind"  # it measures memory, and nothing that a break of one sign changes
FAILED = re.compile(r"^--- FAIL: (\w+)", re.MULTILINE)


def break_line(code: str, line: str) -> str:
    """Make the break again that the tool describes in this line of its report."""
    kind, row, column, _ = read_place(line)
    lines = code.encode().split(b"\n")  # Go counts bytes, and a comment can have an "ü"
    before, rest = lines[row - 1][: column - 1], lines[row - 1][column - 1 :]
    for right, wrong in OTHERS[kind].items():  # the longer signs stand first
        if rest.startswith(right.encode()):
            lines[row - 1] = before + wrong.encode() + rest[len(right) :]
            return b"\n".join(lines).decode()
    raise SystemExit(f"nothing to break at {line}")


def read_place(line: str) -> tuple[str, int, int, str]:
    found = PLACE.match(line)
    if not found:
        raise SystemExit(f"this line of the tool cannot be read: {line}")
    return found[1], int(found[2]), int(found[3]), found[4]


def still_unnoticed(copies: list[Path], lines: list[str]) -> list[str]:
    """Return the lines whose break the whole gateway does not notice either. Each copy tries every nth of them."""
    if failed_tests(copies[0]):  # the others are the same
        raise SystemExit("the tests of the whole gateway fail without any break")

    def try_share(number: int) -> list[str]:
        return [line for line in lines[number :: len(copies)] if not is_noticed(copies[number], line)]

    with ThreadPoolExecutor(len(copies)) as pool:
        left = {line for share in pool.map(try_share, range(len(copies))) for line in share}
    for copy in copies:
        shutil.rmtree(copy, ignore_errors=True)
    return [line for line in lines if line in left]


def is_noticed(copy: Path, line: str) -> bool:
    place = read_place(line)[3]
    file = copy / "gateway" / place
    beside_it = f"./{Path(place).parent.as_posix()}"  # for a report that is older than those tests
    code = file.read_text(encoding="utf-8")
    file.write_text(break_line(code, line), encoding="utf-8")
    try:
        failed = failed_tests(copy, beside_it)
        # On a busy computer a test can fail for another reason. So it must fail again, alone.
        noticed = failed == ["it does not compile"] or bool(failed and failed_tests(copy, beside_it, failed))
    finally:
        file.write_text(code, encoding="utf-8")
    print(f"  the whole gateway {'notices' if noticed else 'DOES NOT NOTICE'} {line}", flush=True)
    return noticed


def failed_tests(copy: Path, beside_it: str = TESTS[0], only: list[str] | None = None) -> list[str]:
    folders = dict.fromkeys([beside_it, *TESTS])
    command = ["go", "test", "-count=1", "-failfast", "-timeout=5m", f"-skip={TAKES_LONG}", *folders]
    if only:
        command.insert(2, f"-run=^({'|'.join(only)})$")
    environment = {**os.environ, "GOCACHE": str(copy / "build-cache")}
    result = subprocess.run(
        command, cwd=copy / "gateway", env=environment, capture_output=True, text=True, encoding="utf-8"
    )
    if result.returncode == 0:
        return []
    return FAILED.findall(result.stdout) or ["it does not compile"]
