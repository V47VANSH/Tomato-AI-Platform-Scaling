"""Tells people that a budget or a limit is nearly used up: writes it down, and sends it to the channels of the team.

The gateway notices it in the moment in which it counts, and puts it into a line in Redis (gateway/internal/limits/
settle.lua). If this stops, alerts wait there.
"""

import asyncio
import json
import logging
from collections.abc import Mapping, Sequence
from typing import Protocol
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncEngine

from control_plane.domain.limits import ChannelKind
from control_plane.domain.problems import Conflict, Invalid, NotFound
from control_plane.domain.sealing import open_credential, seal_credential
from control_plane.repositories import alerts as rows
from control_plane.repositories.alerts import Alert, Delivery, NewAlert, Target
from control_plane.services.visit import Visit

logger = logging.getLogger(__name__)

LOOK_EVERY_SECONDS = 2
MOST_TRIES = 6  # the last one comes about half an hour after the first
SEALED_FOR = "alert channel"  # a sealed address opens only for this purpose

PERIODS = {
    "minute": "this minute",
    "hour": "this hour",
    "day": "today",
    "week": "this week",
    "month": "this month",
    "quarter": "this quarter",
    "total": "in total",
}


class Sender(Protocol):
    async def check(self, address: str) -> str: ...

    async def send(self, address: str, message: Mapping[str, object]) -> str: ...


class Line(Protocol):
    """The line in Redis in which the gateways put alerts."""

    async def read(self) -> list[tuple[str, dict[str, str]]]: ...

    async def remove(self, ids: list[str]) -> None: ...


class AlertChannels:
    """Where a team wants to hear about alerts."""

    def __init__(self, sealing_keys: Sequence[bytes], sender: Sender) -> None:
        self._sealing_keys = sealing_keys  # two while one is replaced. The first one seals
        self._sender = sender

    async def add(self, visit: Visit, name: str, kind: ChannelKind, address: str) -> UUID:
        for channel in await rows.list_channels(visit.connection, visit.team_id):
            if channel.name == name:
                raise Conflict(f'There is a channel with the name "{name}" already.')
        host = await self._sender.check(address)
        sealed = seal_credential(self._sealing_keys[0], address, SEALED_FOR)
        channel_id = await rows.add_channel(visit.connection, visit.team_id, name, kind, sealed, host)
        after = {"name": name, "kind": kind, "host": host}  # never the address
        await visit.record("budget.channel_added", "alert_channels", channel_id, after=after)
        return channel_id

    async def remove(self, visit: Visit, channel_id: UUID) -> None:
        for channel in await rows.list_channels(visit.connection, visit.team_id):
            if channel.id == channel_id:
                await rows.remove_channel(visit.connection, visit.team_id, channel_id)
                before = {"name": channel.name, "kind": channel.kind, "host": channel.host}
                await visit.record("budget.channel_removed", "alert_channels", channel_id, before=before)
                return
        raise NotFound("Your team has no such channel.")

    async def try_out(self, visit: Visit, channel_id: UUID) -> None:
        target = await rows.read_target(visit.connection, visit.team_id, channel_id)
        if target is None:
            raise NotFound("Your team has no such channel.")
        problem = await self.send(target, "This is a test. Alerts of the Tomato AI platform will arrive here.", {})
        if problem:
            raise Invalid(f"The message did not arrive. {problem}")
        await rows.note_result(visit.connection, channel_id, "")
        await visit.record("budget.channel_tested", "alert_channels", channel_id, after={"kind": target.kind})

    async def send(self, target: Target, words: str, details: Mapping[str, object]) -> str:
        """Return what went wrong, or nothing."""
        # A chat room takes only the field "text". A program can use the numbers as well.
        message = {"text": words} if target.kind == "slack" else {"text": words, **details}
        try:
            address = open_credential(self._sealing_keys, target.address_sealed, SEALED_FOR)
            return await self._sender.send(address, message)
        except Invalid as problem:  # its name leads somewhere else now
            return str(problem)
        except ValueError:
            return "Its address cannot be read any more. Please add the channel again."


class Alerting:
    """The task that runs beside the two apps."""

    def __init__(self, line: Line, engine: AsyncEngine, channels: AlertChannels) -> None:
        self._line = line
        self._engine = engine  # one that works for all teams
        self._channels = channels
        self._is_failing = False

    async def run(self) -> None:
        """Look again and again until the task is cancelled."""
        while True:
            await self.look()
            await asyncio.sleep(LOOK_EVERY_SECONDS)

    async def look(self) -> None:
        """Look once. A failure is logged once and never ends the loop."""
        try:
            await self._write_down()
            await self._send_waiting()
        except Exception as error:  # Redis or the database, for whatever reason. The next look tries again
            if not self._is_failing:
                logger.warning("alerts have to wait", extra={"reason": repr(error)})
            self._is_failing = True
            return
        self._is_failing = False

    async def _write_down(self) -> None:
        """First into the database, and only then out of the line. They can come twice, but never get lost."""
        entries = await self._line.read()
        if not entries:
            return
        async with self._engine.begin() as connection:
            for entry_id, fields in entries:
                try:
                    alert = NewAlert.model_validate({**fields, "about": json.loads(fields["about"])})
                except (KeyError, ValueError, ValidationError):
                    logger.error("an alert cannot be read, and is dropped", extra={"entry": entry_id})
                    continue
                await rows.add_alert(connection, alert)
        await self._line.remove([entry_id for entry_id, _ in entries])

    async def _send_waiting(self) -> None:
        async with self._engine.begin() as connection:
            deliveries = await rows.take_deliveries(connection)
            problems = await asyncio.gather(*(self._deliver(delivery) for delivery in deliveries))
            for delivery, problem in zip(deliveries, problems, strict=True):
                await rows.note_result(connection, delivery.target.id, problem)
                if problem and delivery.tries + 1 < MOST_TRIES:
                    await rows.try_later(connection, delivery)
                else:
                    await rows.end_delivery(connection, delivery)

    async def _deliver(self, delivery: Delivery) -> str:
        return await self._channels.send(
            delivery.target, say(delivery.alert), {"alert": delivery.alert.model_dump(mode="json")}
        )


def say(alert: Alert) -> str:
    """One sentence for people: 'Customer Support has used 75% of its budget this month: ₹7,500 of ₹10,000.'"""
    amounts = f"{write(alert, alert.used)} of {write(alert, alert.allowed)}"
    when = PERIODS.get(alert.period, alert.period)
    if not alert.name:
        return f"{alert.team} has used {alert.percent}% of its budget {when}: {amounts}."
    who = alert.subject or "Everybody together"
    return f'{who} has used {alert.percent}% of the limit "{alert.name}" {when}: {amounts}.'


def write(alert: Alert, amount: int) -> str:
    if alert.what == "money":
        return f"₹{amount / 1_000_000:,.2f}".removesuffix(".00")
    return f"{amount:,} {alert.what}"
