"""What goes wrong with a library, whichever kind it is."""

from __future__ import annotations


class LibraryError(Exception):
    """A library couldn't do what was asked, or doesn't do it. `status`: the HTTP status to
    answer with, where there is one."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.message = message  # (written by Humpback: safe to show)
        self.status = status
