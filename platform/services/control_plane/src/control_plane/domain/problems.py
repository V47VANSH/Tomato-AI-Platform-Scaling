"""Why something was not done, in words for the person who asked. The API turns each kind into its status."""


class Problem(Exception):
    """The message is shown in the console, so it says what to do and never repeats a secret."""


class NotAllowed(Problem):
    """Their role does not allow it."""


class NotFound(Problem):
    """It does not exist, or they must not learn that it does."""


class Conflict(Problem):
    """It does not fit what is there already, such as a name that is taken."""
