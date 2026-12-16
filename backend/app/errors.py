"""The error envelope every API refusal uses."""

from typing import ClassVar


class ApiError(Exception):
    """A request the API refuses, with a stable code and HTTP status.

    The handler registered in `app.main` turns one into the
    `{"code", "detail"}` body, so no route builds that shape by hand.
    """

    code: ClassVar[str]
    status_code: ClassVar[int]

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail
