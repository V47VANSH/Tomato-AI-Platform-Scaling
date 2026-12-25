"""What nobody may do alone: one person asks, and somebody else decides (docs/decisions/0015)."""

from uuid import UUID

from control_plane.domain.budgets import Period
from control_plane.domain.change_requests import BiggerCap, MoreAccess, NewEndpoint, NewTools, Release
from control_plane.domain.problems import Conflict, Invalid, NeedsSecondPerson, NotAllowed, NotFound
from control_plane.repositories import change_requests as rows
from control_plane.repositories import policies
from control_plane.repositories.change_requests import ChangeRequest
from control_plane.services import access, prompts, provider_accounts, tool_servers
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
    before = request.proposal.model_dump(mode="json")
    await visit.record("request.withdrawn", "change_requests", request_id, before=before)


# A decision, what it changes and the entries in the audit log are saved together or not at all. There is a function for
# each kind of request, because each needs another right.


async def decide_on_cap(visit: Visit, request_id: UUID, *, is_approved: bool, reason: str | None) -> None:
    request = await rows.read_request(visit.connection, request_id)
    if request is None or not isinstance(request.proposal, BiggerCap):
        raise NotFound("There is no such request.")
    await decide(visit, request, is_approved=is_approved, reason=reason)
    if is_approved:
        await raise_cap(visit, request.team_id, request.proposal)
    await record_decision(visit, request, is_approved=is_approved, reason=reason)


async def decide_on_endpoint(visit: Visit, request_id: UUID, *, is_approved: bool, reason: str | None) -> None:
    request = await rows.read_request(visit.connection, request_id)
    if request is None or not isinstance(request.proposal, NewEndpoint):
        raise NotFound("There is no such request.")
    await decide(visit, request, is_approved=is_approved, reason=reason)
    account_id = request.proposal.account_id
    await provider_accounts.approve_or_refuse(visit, account_id, request.team_id, is_approved=is_approved)
    await record_decision(visit, request, is_approved=is_approved, reason=reason)


async def decide_on_tools(visit: Visit, request_id: UUID, *, is_approved: bool, reason: str | None) -> None:
    request = await rows.read_request(visit.connection, request_id)
    if request is None or not isinstance(request.proposal, NewTools):
        raise NotFound("There is no such request.")
    await decide(visit, request, is_approved=is_approved, reason=reason)
    await tool_servers.approve_or_refuse(visit, request.proposal, request.team_id, is_approved=is_approved)
    await record_decision(visit, request, is_approved=is_approved, reason=reason)


async def decide_on_access(visit: Visit, request_id: UUID, *, is_approved: bool, reason: str | None) -> None:
    request = await rows.read_request(visit.connection, request_id)
    if request is None or not isinstance(request.proposal, MoreAccess) or request.decided_in_team_id != visit.team_id:
        raise NotFound("There is no such request.")
    await access.find_to_manage(visit, request.proposal.thing_id)
    await decide(visit, request, is_approved=is_approved, reason=reason)
    if is_approved:
        await access.give_as_asked(visit, request.team_id, request.proposal)
    # In our own log, because we cannot write into theirs. They see the decision beside their request.
    await record_decision(visit, request, is_approved=is_approved, reason=reason, team=visit.team_id)


async def decide_on_release(visit: Visit, request_id: UUID, *, is_approved: bool, reason: str | None) -> None:
    request = await rows.read_request(visit.connection, request_id)
    if request is None or not isinstance(request.proposal, Release) or request.team_id != visit.team_id:
        raise NotFound("There is no such request.")
    await decide(visit, request, is_approved=is_approved, reason=reason)
    if is_approved:
        await prompts.release_as_asked(visit, request.proposal)
    await record_decision(visit, request, is_approved=is_approved, reason=reason)


async def decide(visit: Visit, request: ChangeRequest, *, is_approved: bool, reason: str | None) -> None:
    if request.requested_by == visit.person.id:
        raise NeedsSecondPerson("You asked for this yourself, so somebody else has to decide.")
    if not is_approved and not reason:
        raise Invalid("Please write why, so that they know what to do.")
    if not await rows.decide(visit.connection, request.id, visit.person.id, is_approved=is_approved, reason=reason):
        raise Conflict("Somebody decided this already, or it was withdrawn.")


async def record_decision(
    visit: Visit, request: ChangeRequest, *, is_approved: bool, reason: str | None, team: UUID | None = None
) -> None:
    action = "request.approved" if is_approved else "request.refused"
    after = {**request.proposal.model_dump(mode="json"), "requested_by": request.requested_by, "reason": reason}
    await visit.record(action, "change_requests", request.id, after=after, team=team or request.team_id)


async def raise_cap(visit: Visit, team_id: UUID, wish: BiggerCap) -> None:
    budget = await policies.read_budget(visit.connection, team_id, wish.period)
    if budget.cap_micro_inr != wish.from_micro_inr:
        raise Conflict("The cap was changed after they asked, so this is not the step you see. Refuse it instead.")
    await policies.set_cap(visit.connection, team_id, wish.period, wish.to_micro_inr)
    before, after = {"cap_micro_inr": wish.from_micro_inr}, {"cap_micro_inr": wish.to_micro_inr}
    await visit.record("budget.cap_set", "budgets", wish.period, before=before, after=after, team=team_id)
