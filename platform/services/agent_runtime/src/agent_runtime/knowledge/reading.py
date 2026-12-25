"""Has a file read by a process of its own, which gets little memory and time (see reader.py)."""

import asyncio
import json
import sys

from agent_runtime.knowledge.reader import MOST_SECONDS, CannotRead, Section


async def read_file(kind: str, content: bytes) -> list[Section]:
    reader = await asyncio.create_subprocess_exec(
        *(sys.executable, "-m", "agent_runtime.knowledge.reader", kind),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env={},  # it needs no password, so it gets none
    )
    try:
        async with asyncio.timeout(MOST_SECONDS):
            written, _ = await reader.communicate(content)
    except TimeoutError as error:
        reader.kill()
        await reader.wait()
        raise CannotRead("This file takes too long to read. Please divide it.") from error
    if reader.returncode != 0:
        raise CannotRead("This file needs too much memory to be read. Please divide it.")
    answer = json.loads(written)
    if "problem" in answer:
        raise CannotRead(answer["problem"])
    return [Section(**section) for section in answer["sections"]]
