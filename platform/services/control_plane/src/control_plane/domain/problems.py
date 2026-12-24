"""Why something was not done, in words for the person who asked. The API turns each kind into its status."""


class Problem(Exception):
    """The message is shown in the console, so it says what to do and never repeats a secret."""

    code = "problem"  # for the console's code, which must not depend on the words


class NotSignedIn(Problem):
    """We do not know who is asking."""

    code = "not_signed_in"


class NoAccount(Problem):
    """They signed in, but may not use the console: unknown here, or disabled."""

    code = "no_account"


class PasswordChangeNeeded(Problem):
    """They still have the password that somebody else gave them."""

    code = "password_change_needed"


class NotAllowed(Problem):
    """Their role does not allow it."""

    code = "not_allowed"


class NotFound(Problem):
    """It does not exist, or they must not learn that it does."""

    code = "not_found"


class Conflict(Problem):
    """It does not fit what is there already, such as a name that is taken."""

    code = "conflict"


class OverTheCap(Conflict):
    """More than the Platform team allows this team. A bigger cap can be asked for."""

    code = "over_the_cap"


class NeedsSecondPerson(Conflict):
    """Nobody can do this alone, whatever their role."""

    code = "needs_a_second_person"


class Invalid(Problem):
    """What they sent has the right form, but makes no sense."""

    code = "invalid"


class Unavailable(Problem):
    """Something we need is away. It is not their mistake, and trying again later helps."""

    code = "unavailable"
