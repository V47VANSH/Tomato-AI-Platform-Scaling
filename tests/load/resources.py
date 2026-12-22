"""Note what every container uses while a load test runs, once a second."""

import json
import statistics
import subprocess
import threading
import time
from collections import Counter
from pathlib import Path

WAITS_QUERY = Path(__file__).parent / "database" / "what_it_waits_for.sql"

# Docker prints memory as "26.54MiB / 2GiB". We store MiB.
MEMORY_UNITS = {"KiB": 1 / 1024, "MiB": 1, "GiB": 1024}


class ResourceLog:
    """Put "with ResourceLog(containers) as log:" around the load. Afterwards it knows the usual use and the peaks."""

    def __init__(self, containers: dict[str, str]) -> None:
        self.containers = containers  # "postgres" -> "tomato-load-postgres-1"
        self.samples: list[dict[str, object]] = []
        self.waits: Counter[str] = Counter()
        self._stopped = threading.Event()
        self._threads = [threading.Thread(target=self._watch_containers), threading.Thread(target=self._watch_database)]

    def __enter__(self) -> "ResourceLog":
        for thread in self._threads:
            thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stopped.set()
        for thread in self._threads:
            thread.join()

    def _watch_containers(self) -> None:
        """Docker itself needs about a second to measure, so this loop needs no pause."""
        command = ["docker", "stats", "--no-stream", "--format", "{{json .}}"]
        names = {container: service for service, container in self.containers.items()}
        while not self._stopped.is_set():
            result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
            for line in result.stdout.splitlines():
                stats = json.loads(line)
                if stats["Name"] in names:
                    self.samples.append(
                        {
                            "time": round(time.time(), 1),
                            "service": names[stats["Name"]],
                            "cpu_cores": float(stats["CPUPerc"].rstrip("%")) / 100,
                            "memory_mib": read_memory(stats["MemUsage"]),
                        }
                    )

    def _watch_database(self) -> None:
        query = WAITS_QUERY.read_text(encoding="utf-8")
        psql = ["docker", "exec", "-i", self.containers["postgres"], "psql", "-U", "tomato", "-d", "tomato", "-tA"]
        while not self._stopped.wait(0.5):
            result = subprocess.run(psql, input=query, capture_output=True, text=True, encoding="utf-8")
            self.waits.update(line for line in result.stdout.splitlines() if line)

    def read_cpu(self, service: str) -> float:
        """The usual use, in cores. The median ignores the moments of starting and stopping."""
        values = [float(str(sample["cpu_cores"])) for sample in self.samples if sample["service"] == service]
        return statistics.median(values) if values else 0

    def read_memory_peak(self, service: str) -> float:
        values = [float(str(sample["memory_mib"])) for sample in self.samples if sample["service"] == service]
        return max(values, default=0)

    def describe_waits(self) -> str:
        """The most common reason, such as "Lock advisory 93%"."""
        if not self.waits:
            return "-"
        reason, count = self.waits.most_common(1)[0]
        return f"{reason} {100 * count // self.waits.total()}%"


def read_memory(text: str) -> float:
    """Turn "26.54MiB / 2GiB" into 26.54."""
    used = text.split(" / ")[0]
    for unit, factor in MEMORY_UNITS.items():
        if used.endswith(unit):
            return float(used.removesuffix(unit)) * factor
    return 0
