"""Deciding about refunds for customers, and which teams may give any."""

from uuid import UUID

from control_plane.domain.problems import Conflict, NotFound
from control_plane.domain.refunds import RefundRules
from control_plane.repositories import refunds as rows
from control_plane.repositories import teams
from control_plane.services.visit import Visit


async def decide(visit: Visit, refund_id: UUID, *, is_approved: bool, note: str) -> None:
    """The customer sees it in the chat a few seconds later."""
    found = await rows.list_refunds(visit.connection, visit.team_id, refund_id)
    if not found:
        raise NotFound("There is no such refund.")
    [refund] = found
    is_first = await rows.decide(
        visit.connection, visit.team_id, refund_id, visit.person.id, is_approved=is_approved, note=note
    )
    if not is_first:
        raise Conflict("This refund was decided already.")
    after = {"name": refund.order_number, "amount_micro_inr": refund.amount_micro_inr, "note": note}
    action = "refund.approved" if is_approved else "refund.refused"
    await visit.record(action, "refunds", refund_id, before={"status": "waiting"}, after=after)


async def set_rules(visit: Visit, team_id: UUID, wish: RefundRules | None) -> None:
    """None: this team serves customers no more. Its chat is closed within seconds."""
    if await teams.lock_team(visit.connection, team_id) is None:
        raise NotFound("There is no such team.")
    before = await rows.read_rules(visit.connection, team_id)
    if wish is None:
        await rows.remove_rules(visit.connection, team_id)
    else:
        await rows.save_rules(visit.connection, team_id, wish)
    await visit.record(
        "team.refund_rules_changed",
        "refund_rules",
        team_id,
        before=before.model_dump() if before else None,
        after=wish.model_dump() if wish else None,
        team=team_id,
    )
