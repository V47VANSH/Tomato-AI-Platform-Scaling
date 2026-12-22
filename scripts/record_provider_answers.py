"""Record one real answer of each kind from every provider, as test data for the gateway.

Run:  python scripts/record_provider_answers.py            all providers
      python scripts/record_provider_answers.py groq       only this one

It records only what is missing, because each request uses the provider's free quota. To record an answer again, delete
its file first. When a provider answers with an error, that is kept as well: every provider has its own way to say no.

It reads the keys from .env, sends invented questions, and never writes a key or the id of our account. Look at the new
files before you commit them.

It uses only Python's standard library, so it runs before anything is installed.
"""

import json
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPOSITORY = Path(__file__).resolve().parent.parent
RECORDINGS = REPOSITORY / "gateway" / "internal" / "providers" / "testdata"

# Free models can be slow. One took almost a minute for a short answer.
LONGEST_WAIT_SECONDS = 180


@dataclass
class Source:
    """One model that we record, and where to reach it."""

    folder: str
    address: str
    key_variable: str
    model: str


GEMINI_ADDRESS = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"

SOURCES = [
    Source("gemini", GEMINI_ADDRESS, "GEMINI_API_KEY", "gemini-3.5-flash-lite"),
    # The same provider, but an open model that behaves differently.
    Source("gemini-gemma", GEMINI_ADDRESS, "GEMINI_API_KEY", "gemma-4-31b-it"),
    Source("groq", "https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY", "openai/gpt-oss-120b"),
    Source(
        "openrouter",
        "https://openrouter.ai/api/v1/chat/completions",
        "OPENROUTER_API_KEY",
        "nvidia/nemotron-3.5-lightning:free",
    ),
]

WORDS_QUESTION = {"messages": [{"role": "user", "content": "In one short sentence: what is a refund?"}]}
TOOL_QUESTION = {
    "messages": [{"role": "user", "content": "What is the status of order 1042? Use the tool."}],
    "tools": [
        {
            "type": "function",
            "function": {
                "name": "lookup_order",
                "description": "Reads one order",
                "parameters": {
                    "type": "object",
                    "properties": {"order_id": {"type": "string"}},
                    "required": ["order_id"],
                },
            },
        }
    ],
}
STREAMED = {"stream": True, "stream_options": {"include_usage": True}}

# File name  ->  what is asked, without the model.
KINDS: dict[str, dict[str, Any]] = {
    "plain.json": WORDS_QUESTION,
    "streamed.txt": {**WORDS_QUESTION, **STREAMED},
    "tool_call.json": TOOL_QUESTION,
    "streamed_tool_call.txt": {**TOOL_QUESTION, **STREAMED},
    # Wrong on purpose. The gateway must know a mistake of ours, such as a wrong key, from a mistake of the caller.
    "refused_key.json": WORDS_QUESTION,
    "refused_model.json": {**WORDS_QUESTION, "model": "no-such-model"},
    "refused_request.json": {"messages": [{"role": "no-such-role", "content": "Hello"}]},
}
WRONG_KEY = "this-is-not-a-key"


def read_env_file() -> dict[str, str]:
    """Read the lines NAME=value of .env."""
    settings = {}
    for line in (REPOSITORY / ".env").read_text(encoding="utf-8-sig").splitlines():
        if "=" in line and not line.startswith("#"):
            name, _, value = line.partition("=")
            settings[name.strip()] = value.strip().strip("\"'")
    return settings


@dataclass
class Answer:
    status: int
    text: str
    headers: dict[str, str]


def ask(source: Source, key: str, question: dict[str, Any]) -> Answer:
    """Send one request and return the exact answer, also when it is an error."""
    request = urllib.request.Request(
        source.address,
        data=json.dumps({"model": source.model, "max_tokens": 1000, **question}).encode(),
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            # Some providers refuse Python's own name for itself.
            "User-Agent": "provider-recorder/1.0",
        },
    )
    try:
        response = urllib.request.urlopen(request, timeout=LONGEST_WAIT_SECONDS)
    except urllib.error.HTTPError as error:
        response = error  # an answer like any other, with a status such as 429
    with response:
        text = response.read().decode("utf-8")
        return Answer(response.status, hide_account(text), choose_headers(dict(response.headers)))


def choose_headers(headers: dict[str, str]) -> dict[str, str]:
    """Keep the headers the gateway will read. Others can identify our account."""
    chosen = {}
    for name, value in headers.items():
        lowercase = name.lower()
        if lowercase == "content-type" or lowercase == "retry-after" or "ratelimit" in lowercase:
            chosen[lowercase] = value
    return dict(sorted(chosen.items()))


def record(source: Source, settings: dict[str, str]) -> list[str]:
    """Record every missing kind of answer from one source. Return what went wrong."""
    key = settings.get(source.key_variable, "")
    if not key:
        return [f"{source.folder}: {source.key_variable} is empty in .env"]

    folder = RECORDINGS / source.folder
    folder.mkdir(parents=True, exist_ok=True)

    problems = []
    for file_name, question in KINDS.items():
        if (folder / file_name).exists():
            continue
        try:
            answer = ask(source, WRONG_KEY if file_name == "refused_key.json" else key, question)
        except (urllib.error.URLError, TimeoutError) as error:
            problems.append(f"{source.folder}/{file_name}: {error}")
            continue

        if contains_a_secret(answer.text, settings):
            problems.append(f"{source.folder}/{file_name}: not saved, because the answer contains a key")
            continue
        chosen_name = choose_file_name(file_name, answer)
        save(folder, chosen_name, source, answer)
        if chosen_name != file_name:
            problems.append(f"{source.folder}/{file_name}: failed, kept as {chosen_name}")
    return problems


def choose_file_name(wanted: str, answer: Answer) -> str:
    """An answer that failed gets another name, so that it never passes for a good one."""
    if answer.status != 200 and not wanted.startswith("refused_"):
        return f"error_{answer.status}.json"

    # A stream can begin with status 200 and still break. Only [DONE] at the end proves that it is complete.
    is_stream = wanted.endswith(".txt")
    if is_stream and not answer.text.rstrip().endswith("data: [DONE]"):
        return "streamed_broken.txt"
    return wanted


def save(folder: Path, file_name: str, source: Source, answer: Answer) -> None:
    """Write the exact answer, and note its headers in about.json beside it."""
    (folder / file_name).write_text(answer.text, encoding="utf-8", newline="")

    about_path = folder / "about.json"
    about: dict[str, Any] = {"model": source.model, "headers": {}}
    if about_path.exists():
        about = json.loads(about_path.read_text(encoding="utf-8"))
    about["headers"][file_name] = answer.headers
    if file_name.startswith("refused_"):
        about.setdefault("statuses", {})[file_name] = answer.status
    about_path.write_text(json.dumps(about, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"recorded {source.folder}/{file_name}", flush=True)


def hide_account(text: str) -> str:
    """Hide who we are at the provider. Matches "user_id":"user_abc" and keeps only the name of the field."""
    return re.sub(r'("user_id":\s*)"[^"]*"', r'\1"[hidden]"', text)


def contains_a_secret(text: str, settings: dict[str, str]) -> bool:
    for name, value in settings.items():
        is_secret = name.endswith(("_KEY", "_TOKEN", "_PASSWORD"))
        if is_secret and value and value in text:
            return True
    return False


def main() -> int:
    wanted = sys.argv[1:] or [source.folder for source in SOURCES]
    chosen = [source for source in SOURCES if source.folder in wanted]
    settings = read_env_file()

    # Different providers at the same time, but one request at a time to each.
    with ThreadPoolExecutor() as pool:
        results = list(pool.map(lambda source: record(source, settings), chosen))

    problems = [problem for result in results for problem in result]
    for problem in problems:
        print("PROBLEM", problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
