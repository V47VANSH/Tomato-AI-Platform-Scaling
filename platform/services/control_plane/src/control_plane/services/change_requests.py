"""What nobody may do alone: one person asks, and somebody else decides (docs/decisions/0015)."""

from uuid import UUID

from control_plane.domain.budgets import Period
from control_plane.domain.change_requests import BiggerCap
from control_plane.domain.problems import Conflict, Invalid, NeedsSecondPerson, NotAllowed, NotFound
from control_plane.repositories import change_requests as rows
from control_plane.repositories import policies
from control_plane.repositories.change_requests import ChangeRequest
from control_plane.services.visit import Visit


async def ask_for_bigger_cap(visit: Visit, period: Period, cap_micro_inr: int, note: str) -> UUID:
    cap = (await policies.read_budget(visit.connection, visit.team_id, period)).cap_micro_inr
    if cap is None:
        raise Conflict("The Platform team has set no cap here, so there is nothing to ask for.")
    if cap_micro_inr <= cap:
        raise Invalid("That is not more than the cap of today.")
    wish = BiggerCap(period=period, from_micro_inr=cap, to_micro_inr=cap_micro_inr)
    request_id = await rows.add_request(visit.connection, visit.team_id, visit.person.id, wish, note)
    if request_id is None:
        raise Conflict("Somebody asked for a bigger cap here already. It has to be decided or withdrawn first.")
    await visit.record("request.created", "change_requests", request_id, after={**wish.model_dump(), "note": note})
    return request_id


async def withdraw(visit: Visit, request_id: UUID) -> None:
    request = await rows.read_request(visit.connection, request_id)
    if request is None or request.team_id != visit.team_id:
        raise NotFound("There is no such request.")
    if request.requested_by != visit.person.id:
        raise NotAllowed("Only the person who asked can withdraw it.")
    if not await rows.withdraw(visit.connection, request_id):
        raise Conflict("It was decided already.")
    await visit.record("request.withdrawn", "change_requests", request_id, before=request.proposal.model_dump())


async def decide_on_cap(visit: Visit, request_id: UUID, *, is_approved: bool, reason: str | None) -> None:
    """The decision, the new cap and both entries in the team's audit log are saved together or not at all."""
    request = await rows.read_request(visit.connection, request_id)
    if request is None:
        raise NotFound("There is no such request.")
    if request.requested_by == visit.person.id:
        raise NeedsSecondPerson("You asked for this yourself, so somebody else has to decide.")
    if not is_approved and not reason:
        raise Invalid("Please write why, so that the team knows what to do.")
    if not await rows.decide(visit.connection, request_id, visit.person.id, is_approved=is_approved, reason=reason):
        raise Conflict("Somebody decided this already, or it was withdrawn.")
    if is_approved:
        await raise_cap(visit, request)
    action = "request.approved" if is_approved else "request.refused"
    after = {**request.proposal.model_dump(), "requested_by": request.requested_by, "reason": reason}
    await visit.record(action, "change_requests", request_id, after=after, team=request.team_id)


async def raise_cap(visit: Visit, request: ChangeRequest) -> None:
    wish = request.proposal
    budget = await policies.read_budget(visit.connection, request.team_id, wish.period)
    if budget.cap_micro_inr != wish.from_micro_inr:
        raise Conflict("The cap was changed after they asked, so this is not the step you see. Refuse it instead.")
    await policies.set_cap(visit.connection, request.team_id, wish.period, wish.to_micro_inr)
    before, after = {"cap_micro_inr": wish.from_micro_inr}, {"cap_micro_inr": wish.to_micro_inr}
    await visit.record("budget.cap_set", "budgets", wish.period, before=before, after=after, team=request.team_id)
