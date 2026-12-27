"""Draw the charts in docs/charts from test runs that are kept in this repository.

Run:  python scripts/draw_charts.py            draws them again
      python scripts/draw_charts.py --check    only looks whether they still show what the runs say. CI runs this

No number is typed in here, except the estimates for the launch, which come from docs/operations. So a chart cannot say
anything that a run does not say. What they mean is in docs/scaling. It uses only Python's standard library.
"""

import csv
import math
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from html import escape
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parent.parent
CHARTS = REPOSITORY / "docs" / "charts"
LOAD_RUN = REPOSITORY / "tests/load/runs/8394a05/results.md"
WAVE_RUN = REPOSITORY / "tests/kubernetes/runs/91f17b4"

# The estimates of docs/operations, "Capacity plan".
LAUNCH_REQUESTS = 17  # a second, 40 teams at their peak
LAUNCH_STREAMS = 333  # answers in progress at once
LAUNCH_TOKENS = 3_500_000  # a minute
FREE_TOKENS = 8_000  # a minute, a free model of Groq
STREAMS_OF_A_GATEWAY = 500  # what one copy accepts, docs/decisions/0035
TRACES_KEPT_GB, TRACE_DISK_GB = 120, 250

PAPER, INK, QUIET, GRID, FRAME = "#ffffff", "#191919", "#666666", "#e6e6e6", "#d9d9d9"
BLUE, ORANGE = "#257de0", "#f47230"
FONT = "system-ui, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"

Point = tuple[float, float]


class Drawing:
    """A picture with a title and one sentence that says what to see."""

    def __init__(self, width: int, height: int, title: str, says: str) -> None:
        self.head = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'font-family="{FONT}" role="img" aria-label="{escape(title + ". " + says)}">'
        )
        self.parts = [
            f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="8" fill="{PAPER}" stroke="{FRAME}"/>'
        ]
        self.text(24, 34, title, size=18, weight=600)
        self.text(24, 56, says, size=13, color=QUIET)

    def text(
        self, x: float, y: float, words: str, *, size: int = 12, color: str = INK, weight: int = 400, at: str = "start"
    ) -> None:
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" fill="{color}" '
            f'text-anchor="{at}">{escape(words)}</text>'
        )

    def line(self, points: list[Point], color: str, width: float = 2, dash: str = "") -> None:
        path = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        dashed = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(
            f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="{width}" '
            f'stroke-linejoin="round" stroke-linecap="round"{dashed}/>'
        )

    def dot(self, x: float, y: float, color: str, *, is_hollow: bool = False) -> None:
        fill, edge = (PAPER, color) if is_hollow else (color, PAPER)
        self.parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{fill}" stroke="{edge}" stroke-width="2"/>')

    def cover(self, x: float, y: float, width: float, height: float) -> None:
        """Paper under words that would otherwise lie on a line."""
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{width:.1f}" height="{height:.1f}" fill="{PAPER}"/>')

    def finish(self) -> str:
        return "\n".join([self.head, *self.parts, "</svg>"]) + "\n"


@dataclass
class Panel:
    """One small chart inside a drawing. It turns values into places."""

    drawing: Drawing
    left: float
    top: float
    width: float
    height: float
    most_x: float
    most_y: float

    def x(self, value: float) -> float:
        return self.left + self.width * value / self.most_x

    def y(self, value: float) -> float:
        return self.top + self.height * (1 - value / self.most_y)

    def draw_frame(
        self, title: str, x_marks: dict[float, str], y_marks: list[float], write: Callable[[float], str]
    ) -> None:
        self.drawing.text(self.left, self.top - 14, title, size=13, weight=600)
        for value in y_marks:
            color = QUIET if value == 0 else GRID
            self.drawing.line([(self.left, self.y(value)), (self.left + self.width, self.y(value))], color, 1)
            self.drawing.text(self.left - 8, self.y(value) + 4, write(value), size=11, color=QUIET, at="end")
        for value, words in x_marks.items():
            self.drawing.text(self.x(value), self.top + self.height + 18, words, size=11, color=QUIET, at="middle")

    def draw_line(self, points: list[Point], color: str, *, has_dots: bool = True) -> None:
        places = [(self.x(x), self.y(y)) for x, y in points]
        self.drawing.line(places, color)
        if has_dots:
            for x, y in places:
                self.drawing.dot(x, y, color)


def short(value: float) -> str:
    return f"{value:,.0f}"


def percent(value: float) -> str:
    return f"{value:.0f}%"


def marks_up_to(most: float) -> tuple[float, list[float]]:
    """A round number a little above the highest value, and the lines up to it."""
    step = 10 ** math.floor(math.log10(most))
    for part in (0.2, 0.25, 0.5, 1, 2, 2.5):
        count = math.ceil(most * 1.05 / (step * part))
        if count <= 5:
            return count * step * part, [step * part * number for number in range(count + 1)]
    raise ValueError(most)


# ---------------------------------------------------------------- the load run


def read_load_run() -> dict[str, list[dict[str, float]]]:
    """For each test its steps: callers, answers a second, delays, refusals and CPU."""
    tests: dict[str, list[dict[str, float]]] = {}
    name = ""
    for line in LOAD_RUN.read_text(encoding="utf-8").splitlines():
        if line.startswith("### "):
            name = line[4:]
            tests[name] = []
        elif name and re.match(r"\| \d", line):
            callers, rate, delays, refused, _, cpu, _, database, *_ = [
                cell.strip() for cell in line.strip("|").split("|")
            ]
            p50, p95, p99 = (float(value) for value in delays.split("/"))
            numbers = {"callers": callers, "rate": rate, "refused": refused, "cpu": cpu, "database": database}
            step = {key: float(value.replace(",", "").rstrip("%")) for key, value in numbers.items()}
            tests[name].append({**step, "p50": p50, "p95": p95, "p99": p99})
    return tests


def draw_growth(tests: dict[str, list[dict[str, float]]]) -> str:
    alone, both = tests["gateway-stream"], tests["two-gateways"]
    drawing = Drawing(
        960,
        640,
        "More callers at once: the CPU runs out first, and the limit keeps the delay low",
        "Each caller sends the next request at once. A gateway has 2 cores, and accepts 500 answers at once.",
    )
    drawing.dot(29, 78, BLUE)
    drawing.text(42, 82, "One gateway without its limit, to find where it breaks")
    drawing.dot(389, 78, ORANGE)
    drawing.text(402, 82, "Two gateways behind the proxy with their limits, as in real life")

    def share_refused(step: dict[str, float]) -> float:
        # The run counts refusals over the ten seconds of a step, and answers for each second of it.
        return 100 * step["refused"] / (step["refused"] + 10 * step["rate"])

    x_marks = {500.0: "500", 1000.0: "1,000", 1500.0: "1,500", 2000.0: "2,000 callers"}
    panels = [
        ("Answers a second", lambda step: step["rate"], short),
        ("Delay we add, 95 of 100 callers, ms", lambda step: step["p95"], short),
        ("CPU of each gateway, of its 2 cores", lambda step: step["cpu"], percent),
        ('Told "come back in a second"', share_refused, percent),
    ]
    for number, (title, pick, write) in enumerate(panels):
        most = 100.0 if write is percent else max(pick(step) for step in alone + both)
        most, lines = (100.0, [0.0, 25.0, 50.0, 75.0, 100.0]) if write is percent else marks_up_to(most)
        panel = Panel(drawing, 76 + number % 2 * 460, 136 + number // 2 * 260, 370, 180, 2000, most)
        panel.draw_frame(title, x_marks, lines, write)
        for steps, color in ((alone, BLUE), (both, ORANGE)):
            panel.draw_line([(step["callers"], pick(step)) for step in steps], color)
        end_alone, end_both = pick(alone[-1]), pick(both[-1])
        for value, other in ((end_alone, end_both), (end_both, end_alone)):
            has_room_below = panel.y(value) < panel.y(0) - 20
            below = value < other and has_room_below
            drawing.text(panel.x(2000) + 6, panel.y(value) + (18 if below else -9), write(value), weight=600, at="end")
    drawing.text(24, 622, "From tests/load/runs/8394a05. Everything ran on one computer.", size=11, color=QUIET)
    return drawing.finish()


PARTS = [  # test, name, and what was full in the end
    ("gateway-stream", "Gateway, 2 cores", "its CPU"),
    ("cache-hits", "Gateway, answer already known", "its CPU"),
    ("tools", "Gateway for tools, 1 core", "its CPU"),
    ("cache-new-questions", "Cache, only new questions", "nothing yet, at 538"),
    ("control-database", "Control plane, half a core", "its CPU"),
    ("console-page", "Console, a whole page", "CPU of the control plane"),
    ("add-traces", "Traces, 100 in each delivery", "CPU of Postgres"),
    ("add-usage", "Ledger, 500 rows in each", "waiting for each other"),
    ("audit-one-team", "Audit log of one team", "waiting for each other"),
]


def draw_parts(tests: dict[str, list[dict[str, float]]]) -> str:
    drawing = Drawing(
        960,
        690,
        "Each part alone: how much it does a second when more callers come",
        "Where a line turns flat or falls, the part is full. The words under each name say what ran out.",
    )
    for number, (test, name, full) in enumerate(PARTS):
        steps = tests[test]
        most, lines = marks_up_to(1.2 * max(step["rate"] for step in steps))  # room for the number above the best
        places = [float(index) for index in range(len(steps))]
        panel = Panel(drawing, 76 + number % 3 * 305, 136 + number // 3 * 185, 220, 95, len(steps) - 0.8, most)
        panel.draw_frame(name, {}, [lines[0], lines[-1]], short)
        panel.draw_line([(place + 0.1, step["rate"]) for place, step in zip(places, steps, strict=True)], BLUE)
        for place, step in zip(places, steps, strict=True):
            drawing.text(
                panel.x(place + 0.1), panel.top + 113, short(step["callers"]), size=11, color=QUIET, at="middle"
            )
        best = max(range(len(steps)), key=lambda index: steps[index]["rate"])
        drawing.text(
            panel.x(best + 0.1), panel.y(steps[best]["rate"]) - 9, short(steps[best]["rate"]), weight=600, at="middle"
        )
        drawing.text(panel.left, panel.top + 130, f"Full: {full}", size=11, color=QUIET)
    drawing.text(
        24,
        672,
        "Under each line: callers at once. From tests/load/runs/8394a05, on one computer.",
        size=11,
        color=QUIET,
    )
    return drawing.finish()


def draw_what_breaks_first(tests: dict[str, list[dict[str, float]]]) -> str:
    def best(test: str, times: int = 1) -> float:
        return times * max(step["rate"] for step in tests[test]) / LAUNCH_REQUESTS

    is_measured = True
    parts = [
        ("Free provider account", FREE_TOKENS / LAUNCH_TOKENS, not is_measured, "tokens a minute: buy a paid account"),
        (
            "Disk for traces, 250 GB",
            TRACE_DISK_GB / TRACES_KEPT_GB,
            not is_measured,
            "then ClickHouse and object storage",
        ),
        (
            "Gateways, 2 copies",
            2 * STREAMS_OF_A_GATEWAY / LAUNCH_STREAMS,
            not is_measured,
            "answers at once. Then copies are added",
        ),
        (
            "Gateways, 8 copies",
            8 * STREAMS_OF_A_GATEWAY / LAUNCH_STREAMS,
            not is_measured,
            "the most that the autoscaler may start",
        ),
        (
            "Models of the cache",
            best("cache-new-questions"),
            is_measured,
            "then it finds less, and nobody gets an error",
        ),
        ("Traces into Postgres", best("add-traces", 100), is_measured, "with two ingesters"),
        ("Ledger", best("add-usage", 500), is_measured, "with one ingester"),
    ]
    drawing = Drawing(
        960,
        470,
        "What breaks first: how many times the launch each part can carry",
        "The launch is 40 teams at their peak: 17 requests a second, 333 answers at once. Each step is ten times more.",
    )
    drawing.dot(29, 78, BLUE)
    drawing.text(42, 82, "Measured in a load test")
    drawing.dot(209, 78, BLUE, is_hollow=True)
    drawing.text(222, 82, "Calculated")
    left, top, step, decade = 210, 130, 42, 92
    bottom = top + step * len(parts) - 14

    def x(times: float) -> float:
        return left + decade * (math.log10(times) + 3)

    for power, words in enumerate(("0.001", "0.01", "0.1", "1", "10", "100", "1,000"), start=-3):
        place = x(10**power)
        is_line_to_see = power in (0, 1)
        drawing.line([(place, top - 18), (place, bottom)], INK if is_line_to_see else GRID, 1)
        drawing.text(place, bottom + 18, words + "×", size=11, color=INK if is_line_to_see else QUIET, at="middle")
    drawing.text(x(1), top - 24, "launch", size=11, weight=600, at="middle")
    drawing.text(x(10), top - 24, "10 times", size=11, weight=600, at="middle")
    for number, (name, times, was_measured, remedy) in enumerate(parts):
        y = top + number * step + 8
        drawing.text(left - 16, y + 4, name, at="end", weight=600)
        drawing.line([(x(0.001), y), (x(times), y)], GRID, 2)
        drawing.dot(x(times), y, BLUE, is_hollow=not was_measured)
        words = f"{times:.3f}×" if times < 0.1 else f"{times:,.0f}×"
        drawing.text(x(times) + 12, y + 4, words, weight=600)
        begin = x(times) + 20 + 7.2 * len(words)
        drawing.cover(begin - 4, y - 8, 5.7 * len(remedy) + 8, 16)
        drawing.text(begin, y + 4, remedy, size=11, color=QUIET)
    drawing.text(
        24,
        452,
        "From tests/load/runs/8394a05, and the estimates in docs/operations, “Capacity plan”.",
        size=11,
        color=QUIET,
    )
    return drawing.finish()


# ---------------------------------------------------------------- the wave in Kubernetes


def read_csv(path: Path) -> list[dict[str, float]]:
    with path.open(encoding="utf-8") as file:
        return [{name: float(value or 0) for name, value in row.items()} for row in csv.DictReader(file)]


def draw_wave() -> str:
    gateways, answers = read_csv(WAVE_RUN / "gateways.csv"), read_csv(WAVE_RUN / "answers.csv")
    most_x = max(row["second"] for row in gateways)
    top_copies = max(row["ready"] for row in gateways)
    drawing = Drawing(
        960,
        700,
        f"Kubernetes adds gateways when callers come, and takes them away again: 2 to {top_copies:.0f} and back",
        "A wave of callers in a cluster on one computer. Nobody touched it: the CPU of the gateways decides.",
    )
    x_marks = {float(second): f"{second // 60} min" for second in range(0, int(most_x) + 1, 60)}
    panels = [
        ("Callers at once", [(row["second"], row["callers"]) for row in gateways], ORANGE, short),
        ("Gateways that are ready", as_steps([(row["second"], row["ready"]) for row in gateways]), BLUE, short),
        ("Answers a second", [(row["second"] + 5, row["answered"] / 10) for row in answers], BLUE, short),
        (
            "Delay we add, 95 of 100 callers, ms",
            [(row["second"] + 5, row["delay_p95_ms"]) for row in answers],
            BLUE,
            short,
        ),
    ]
    for number, (title, points, color, write) in enumerate(panels):
        most, lines = marks_up_to(max(y for _, y in points))
        if number == 1:
            most, lines = top_copies + 1, [0.0, 2.0, 4.0, 6.0, 8.0][: int(top_copies) // 2 + 1]
        panel = Panel(drawing, 76, 112 + number * 145, 850, 90, most_x, most)
        panel.draw_frame(title, x_marks, lines if len(lines) < 5 or number == 1 else lines[::2], write)
        panel.draw_line(points, color, has_dots=False)
        x, y = max(points, key=lambda point: point[1])
        drawing.text(panel.x(x), panel.y(y) - 7, write(y), weight=600, at="middle")
    source = WAVE_RUN.relative_to(REPOSITORY)
    drawing.text(
        24,
        682,
        f"From {source}. The load tool and all services shared the cores of one computer.",
        size=11,
        color=QUIET,
    )
    return drawing.finish()


def as_steps(points: list[Point]) -> list[Point]:
    """The number of gateways jumps. A slanted line would show two and a half of them."""
    steps = points[:1]
    for x, y in points[1:]:
        steps += [(x, steps[-1][1]), (x, y)]
    return steps


def main() -> int:
    tests = read_load_run()
    charts = {
        "growth.svg": draw_growth(tests),
        "each-part.svg": draw_parts(tests),
        "what-breaks-first.svg": draw_what_breaks_first(tests),
    }
    if WAVE_RUN.exists():
        charts["autoscaling.svg"] = draw_wave()
    CHARTS.mkdir(exist_ok=True)
    if "--check" in sys.argv:
        old = [
            name
            for name, text in charts.items()
            if not (CHARTS / name).exists() or (CHARTS / name).read_text(encoding="utf-8") != text
        ]
        print(
            f"old: {', '.join(old)}. Run: python scripts/draw_charts.py"
            if old
            else f"all {len(charts)} charts are right"
        )
        return 1 if old else 0
    for name, text in charts.items():
        (CHARTS / name).write_text(text, encoding="utf-8", newline="\n")
        print("drew", (CHARTS / name).relative_to(REPOSITORY))
    return 0


if __name__ == "__main__":
    sys.exit(main())
