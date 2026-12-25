"""Fields that several forms of the console share."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

# "asha.k@tomato.example". The login service looks more closely.
Email = Annotated[
    str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
# "customer-support": for addresses, and for what callers type into their code.
Slug = Annotated[str, StringConstraints(max_length=60, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]
# A note to somebody else, or a reason.
Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
PerMinute = Annotated[int, Field(ge=1, le=1_000_000)]
MicroRupees = Annotated[int, Field(ge=0, le=10**15)]  # up to a billion rupees. 0 is a real budget: spend nothing
Tokens = Annotated[int, Field(ge=0, le=10**15)]
# For a million tokens: up to ₹100,000. No model we know costs that much. The gateway multiplies it by up to ten
# million tokens, and the result has to fit into 64 bits.
Price = Annotated[int, Field(ge=0, le=10**11)]


class Created(BaseModel):
    """The id of what an address has made."""

    id: UUID
