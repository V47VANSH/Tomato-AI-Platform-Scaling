"""Turns a refusal into an answer: {"detail": "...", "code": "..."}. The words are for people, the code for programs."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError

from control_plane.domain import problems
from control_plane.domain.problems import Problem

logger = logging.getLogger(__name__)

STATUS = {
    problems.NotSignedIn: 401,
    problems.NoAccount: 403,
    problems.PasswordChangeNeeded: 403,
    problems.NotAllowed: 403,
    problems.NotFound: 404,
    problems.Conflict: 409,
    problems.OverTheCap: 409,
    problems.NeedsSecondPerson: 409,
    problems.Invalid: 422,
    problems.Unavailable: 503,
}

# What the database refuses by itself, although our code asked first: two people did something at the same moment.
LAST_ADMIN = "TM001"  # a code of our own, from sql_0007
NAME_IS_TAKEN = "23505"
IS_IN_USE = "23503"  # or what it needs has just been removed
# "a\0b": the letter with the number 0 is the only one that Postgres cannot store.
LETTER_ZERO = ("22021", "22P05")  # in a text, and inside JSON


def add_problem_answers(app: FastAPI) -> None:
    app.add_exception_handler(Problem, answer_problem)
    app.add_exception_handler(DBAPIError, answer_database_refusal)
    app.add_exception_handler(RequestValidationError, answer_wrong_form)


async def answer_problem(request: Request, problem: Exception) -> JSONResponse:
    assert isinstance(problem, Problem)  # noqa: S101  registered for nothing else
    status = STATUS[type(problem)]
    if status in (401, 403):  # a security event: it is counted by its status, and the log says who it was
        person = getattr(request.state, "person", None)
        logger.warning("a person was refused", extra={"code": problem.code, "person": person})
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse({"detail": str(problem), "code": problem.code}, status_code=status, headers=headers)


async def answer_database_refusal(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, DBAPIError)  # noqa: S101
    code = getattr(error.orig, "sqlstate", None)
    if code == LAST_ADMIN:
        return await answer_problem(request, problems.Conflict("A team needs at least one admin who can sign in."))
    if code in (NAME_IS_TAKEN, IS_IN_USE):
        words = "Somebody else has changed something here at the same moment. Load the page again and look."
        return await answer_problem(request, problems.Conflict(words))
    if code in LETTER_ZERO:
        return await answer_problem(request, problems.Invalid("A text contains a letter that cannot be stored."))
    raise error


async def answer_wrong_form(_: Request, error: Exception) -> JSONResponse:
    """Name the first wrong field. Never repeat what was written there, because it can be a password."""
    assert isinstance(error, RequestValidationError)  # noqa: S101
    first = error.errors()[0]
    # ("body", "name")  ->  "name".  A mistake in the whole body has no name.
    field = ".".join(str(part) for part in first["loc"][1:]) or None
    # Nobody who has mistyped an email address should have to read "String should match pattern '^[^@\s]+@...'".
    reason = "This is not in the right form" if first["type"] == "string_pattern_mismatch" else first["msg"]
    message = f"{field}: {reason}" if field else str(reason)
    return JSONResponse({"detail": message, "code": problems.Invalid.code, "field": field}, status_code=422)
