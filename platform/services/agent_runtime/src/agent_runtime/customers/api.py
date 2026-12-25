"""The addresses of the support chat:  /v1/customers/...

The program of the chat has a key of an application. For a customer who has signed in there, it gets a pass, and with
the pass it reads and writes this one conversation. The browser of the customer sees neither.
"""

import hashlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, StringConstraints
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine
from tomato_common.conversations import Conversations
from tomato_common.redaction import Redactor

from agent_runtime.agents import storage as agents
from agent_runtime.agents.api import STORABLE, Proof, RefusedCall, find_caller, proof_reader
from agent_runtime.agents.engine import make_title
from agent_runtime.customers import storage as customers
from agent_runtime.customers.invented import CUSTOMERS, Who, make_orders
from agent_runtime.customers.passes import CustomerPass, make_pass, read_pass

MOST_QUESTIONS = 30  # of one customer in an hour
MOST_VISITS = 20  # from one address in an hour
MOST_VISITS_OF_ALL = 2_000  # in a day
CLOSED = RefusedCall(503, "chat_is_closed", "The support chat is closed at the moment. Please try again later.")


class InventedPerson(BaseModel):
    who: Who
    name: str
    about: str


class Visit(BaseModel):
    who: Who
    address: Annotated[str, StringConstraints(max_length=100)]  # of the browser, to count its visits


class NewCustomer(BaseModel):
    customer_id: UUID
    name: str


class PassWish(BaseModel):
    agent: str
    customer_id: UUID


class PassForCustomer(BaseModel):
    secret: str
    ends_at: datetime


class CustomerQuestion(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2_000, pattern=STORABLE)]


class ChatTurn(BaseModel):
    id: UUID
    question: str
    answer: str | None
    status: Literal["working", "done", "failed"]
    asked_at: datetime
    answered_at: datetime | None


class RefundInChat(BaseModel):
    id: UUID
    order_number: str
    items: list[str]
    amount_micro_inr: int
    status: customers.Status
    why: str
    note: str
    created_at: datetime
    decided_at: datetime | None


class OrderInChat(BaseModel):
    number: str
    restaurant: str
    status: Literal["on_the_way", "delivered", "cancelled"]
    ordered_at: datetime
    items: list[str]
    total_micro_inr: int


class Chat(BaseModel):
    name: str
    turns: list[ChatTurn]
    refunds: list[RefundInChat]
    orders: list[OrderInChat]


@dataclass(frozen=True)
class Seat:
    """A customer who came with a good pass, and the transaction in which they are served."""

    connection: AsyncConnection
    customer: customers.Customer
    agent_id: UUID
    team_id: UUID  # of the agent
    application: str


class CustomerAddresses:
    def __init__(self, database: AsyncEngine, conversations: Conversations, *, is_behind_proxy: bool = False) -> None:
        self.is_behind_proxy = is_behind_proxy
        self._database = database
        self._conversations = conversations
        self._redactor = Redactor()

    async def add_visitor(self, proof: Proof, visit: Visit) -> NewCustomer:
        """An invented customer with fresh orders, for this visitor alone."""
        caller = await find_caller(self._database, proof, "customer_passes")
        # Enough to count visits, and not enough to find out an address without trying all of them for this team.
        visitor = hashlib.sha256(f"{caller.team_id} {visit.address}".encode()).hexdigest()[:32]
        now = datetime.now(UTC)
        name = CUSTOMERS[visit.who].name
        async with self._database.begin() as connection:
            of_visitor, of_all = await customers.count_visits(connection, visitor)
            if of_visitor >= MOST_VISITS or of_all >= MOST_VISITS_OF_ALL:
                raise RefusedCall(429, "rate_limit_exceeded", "Too many visits. Please try again in an hour.")
            customer_id = await customers.add_customer(connection, name, visitor)
            for order in make_orders(visit.who, now):
                await customers.add_order(connection, customer_id, order)
        return NewCustomer(customer_id=customer_id, name=name)

    async def give_pass(self, proof: Proof, wish: PassWish) -> PassForCustomer:
        caller = await find_caller(self._database, proof, "customer_passes")
        async with self._database.begin() as connection:
            agent = await agents.find_agent(connection, caller, wish.agent)
            if agent is None or await agents.read_team_that_serves(connection, agent[0]) is None:
                raise CLOSED
            if await customers.find_customer(connection, wish.customer_id) is None:
                raise RefusedCall(404, "customer_not_found", "There is no such customer.")
        customer_pass = CustomerPass(wish.customer_id, agent[0], caller.application)
        secret, ends_at = make_pass(self._conversations, customer_pass, datetime.now(UTC))
        return PassForCustomer(secret=secret, ends_at=ends_at)

    async def read(self, proof: Proof) -> Chat:
        async with self._take_seat(proof) as seat:
            session_id = await agents.find_chat(seat.connection, seat.agent_id, seat.customer.id, seat.application)
            turns = [] if session_id is None else await agents.list_turns(seat.connection, session_id)
            refunds = await customers.list_refunds(seat.connection, seat.customer.id)
            orders = await customers.list_orders(seat.connection, seat.customer.id)
        return Chat(
            name=seat.customer.name,
            turns=[self._show(turn, str(session_id)) for turn in turns],
            refunds=[RefundInChat(**vars(refund)) for refund in refunds],
            orders=[show_order(order) for order in orders],
        )

    async def ask(self, proof: Proof, question: CustomerQuestion) -> None:
        async with self._take_seat(proof) as seat:
            connection, customer_id, agent_id = seat.connection, seat.customer.id, seat.agent_id
            await customers.wait_for_turn(connection, customer_id)
            if await agents.count_questions(connection, customer_id) >= MOST_QUESTIONS:
                raise RefusedCall(429, "rate_limit_exceeded", "That were many questions. Please go on in an hour.")
            shown = self._redactor.clean_text(question.message)
            session_id = await agents.find_chat(connection, agent_id, customer_id, seat.application)
            if session_id is None:
                session_id = await agents.add_session(
                    connection,
                    agent_id,
                    seat.team_id,
                    seat.team_id,
                    None,
                    seat.application,
                    make_title(shown),
                    customer_id,
                )
            sealed = self._conversations.seal(question.message, str(session_id))
            if await agents.add_run(connection, session_id, agent_id, "customer", sealed, shown) is None:
                raise RefusedCall(409, "agent_is_busy", "Please wait for the answer to your last message.")

    @asynccontextmanager
    async def _take_seat(self, proof: Proof) -> AsyncIterator[Seat]:
        kind, _, secret = proof.authorization.partition(" ")
        customer_pass = read_pass(self._conversations, secret, datetime.now(UTC)) if kind.lower() == "bearer" else None
        if customer_pass is None:
            raise RefusedCall(401, "invalid_pass", "This pass is wrong or over. The chat has to get a new one.")
        async with self._database.begin() as connection:
            team_id = await agents.read_team_that_serves(connection, customer_pass.agent_id)
            customer = await customers.find_customer(connection, customer_pass.customer_id)
            if team_id is None or customer is None:
                raise CLOSED
            yield Seat(connection, customer, customer_pass.agent_id, team_id, customer_pass.application)

    def _show(self, turn: agents.Turn, session: str) -> ChatTurn:
        """Why an answer failed is for the team, and not for the customer."""
        is_working = turn.status in ("queued", "running", "waiting")
        answer = None if turn.answer is None else self._conversations.open(turn.answer, session)
        return ChatTurn(
            id=turn.id,
            question=self._conversations.open(turn.question, session) or "",
            answer=answer,
            status="working" if is_working else "done" if answer is not None else "failed",
            asked_at=turn.created_at,
            answered_at=turn.finished_at,
        )


def show_order(order: customers.Order) -> OrderInChat:
    return OrderInChat(
        number=order.number,
        restaurant=order.restaurant,
        status=order.status,
        ordered_at=order.ordered_at,
        items=[item.name if item.quantity == 1 else f"{item.quantity} × {item.name}" for item in order.items],
        total_micro_inr=sum(item.price_micro_inr for item in order.items),
    )


def create_customer_router(addresses: CustomerAddresses) -> APIRouter:
    router = APIRouter(prefix="/v1/customers")
    WithProof = Annotated[Proof, Depends(proof_reader(is_behind_proxy=addresses.is_behind_proxy))]  # noqa: N806  a type

    @router.get("/invented")
    async def list_invented() -> list[InventedPerson]:
        return [InventedPerson(who=who, name=one.name, about=one.about) for who, one in CUSTOMERS.items()]

    @router.post("/visits", status_code=201)
    async def add_visitor(visit: Visit, proof: WithProof) -> NewCustomer:
        return await addresses.add_visitor(proof, visit)

    @router.post("/passes", status_code=201)
    async def give_pass(wish: PassWish, proof: WithProof) -> PassForCustomer:
        return await addresses.give_pass(proof, wish)

    @router.get("/chat")
    async def read_chat(proof: WithProof) -> Chat:
        return await addresses.read(proof)

    @router.post("/chat", status_code=202)
    async def ask(question: CustomerQuestion, proof: WithProof) -> None:
        await addresses.ask(proof, question)

    return router
