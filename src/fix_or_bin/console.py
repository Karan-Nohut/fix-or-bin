"""Error messages, shared by the commands."""

import sys


def print_error(message: str) -> None:
    # A file name may hold control characters, or characters an older Windows terminal cannot show.
    safe = "".join(char if " " <= char <= "~" else char.encode("unicode_escape").decode("ascii") for char in message)
    print(safe, file=sys.stderr)


def reason(error: OSError) -> str:
    """Why it failed, without str(error), which would show full paths such as the held-back folder."""
    cause = getattr(error, "reason", None) or error.strerror
    return str(cause) if cause else type(error).__name__
