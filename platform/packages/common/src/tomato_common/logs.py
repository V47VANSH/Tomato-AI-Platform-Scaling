"""Service logs: one JSON object per line on standard output, with secrets and personal data removed.

Use Python's normal logging. Details go in "extra", and each becomes a field of its own:

    logger.info("a team was created", extra={"team_id": team_id})
"""

import json
import logging
import sys
from datetime import UTC, datetime
from types import TracebackType
from typing import TextIO

from tomato_common.redaction import Redactor
from tomato_common.tracing import current_trace_id

# What Python itself stores in every record, and uvicorn's copy of the message in colour. The rest came from "extra".
BUILT_IN_FIELDS = {*vars(logging.makeLogRecord({})), "message", "asctime", "color_message"}

# These libraries bring handlers of their own, which would print without our cleaning.
LIBRARIES_WITH_OWN_HANDLERS = ["uvicorn", "uvicorn.error", "uvicorn.access"]

# These write the whole address of every call they make. What follows a "?" can be private.
LIBRARIES_THAT_LOG_ADDRESSES = ["httpx", "httpx2", "httpcore", "httpcore2"]


class JsonLineFormatter(logging.Formatter):
    """Turns a log record into one clean line of JSON. Every log line of a service passes through here."""

    def __init__(self, service: str, redactor: Redactor) -> None:
        super().__init__()
        self._service = service
        self._redactor = redactor

    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": self._service,
            "logger": record.name,
            "message": read_message(record),
            "trace_id": current_trace_id.get(),
        }
        for name, value in vars(record).items():
            if name not in BUILT_IN_FIELDS:
                line[name] = value
        if record.exc_info:
            line["error"] = self.formatException(record.exc_info)

        # JSON turns a line break into \n, so a caller cannot forge a second log line.
        return json.dumps(self._redactor.clean(line), ensure_ascii=False)


def read_message(record: logging.LogRecord) -> str:
    """Fill the arguments into the message. A mistake such as "%d" with a text must not cost us the line."""
    try:
        return record.getMessage()
    except (TypeError, ValueError, KeyError):
        return f"{record.msg} (the arguments of this log message do not fit)"


def configure_logs(service: str, level: str, redactor: Redactor, output: TextIO | None = None) -> None:
    """Send all logs of this process, also those of libraries, through our formatter."""
    handler = logging.StreamHandler(output or sys.stdout)
    handler.setFormatter(JsonLineFormatter(service, redactor))

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)

    for name in LIBRARIES_WITH_OWN_HANDLERS:
        library = logging.getLogger(name)
        library.handlers = []
        library.propagate = True

    for name in LIBRARIES_THAT_LOG_ADDRESSES:
        logging.getLogger(name).setLevel(logging.WARNING)

    # When a line cannot be written, Python would print its raw content instead, with any secret in it.
    logging.raiseExceptions = False

    logging.captureWarnings(True)
    sys.excepthook = log_crash


def log_crash(kind: type[BaseException], error: BaseException, traceback: TracebackType | None) -> None:
    """Log an error that nobody caught. Python would print it as it is, with any secret in its text."""
    logging.getLogger("crash").critical("the service stopped", exc_info=(kind, error, traceback))
