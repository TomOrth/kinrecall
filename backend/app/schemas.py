"""Request and response models for the HTTP boundary.

Every route's input is parsed here once, and unknown fields are refused, so
a caller cannot smuggle a field the contract never names.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app import __version__
from app.core.route_engine import Route
from app.core.tasks import ReviewDecision

#: An identifier or name a request may name. Blank is absent, not a value.
NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ErrorResponse(BaseModel):
    """One refusal the API answers with."""

    code: str
    detail: str


class HealthResponse(BaseModel):
    """Liveness payload reporting service version and database reachability."""

    status: Literal["ok", "degraded"]
    service: Literal["kinrecall-api"] = "kinrecall-api"
    version: str = __version__
    database: Literal["ok", "error"]


class PreviewRequest(BaseModel):
    """The amendment a counselor drops into the running app.

    `version_id` targets one appended wording of the amendment; None previews
    the latest. A preview never appends a version itself.
    """

    model_config = ConfigDict(extra="forbid")

    amendment_id: NonBlank
    version_id: int | None = Field(default=None, ge=1)


class TextRequest(BaseModel):
    """The text a counselor loaded. A blank record states nothing."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)

    @field_validator("text")
    @classmethod
    def text_is_not_blank(cls, value: str) -> str:
        """Whitespace is no text, but pasted text is stored verbatim."""
        if not value.strip():
            raise ValueError("text is blank")
        return value


class AssignmentRequest(BaseModel):
    """One explicit human decision. A preview never becomes a task without one."""

    model_config = ConfigDict(extra="forbid")

    amendment_id: NonBlank
    person_id: NonBlank
    review_type: Route
    #: The counselor who made the decision, and who now owns the work.
    reviewer: NonBlank
    owner: NonBlank
    decision: ReviewDecision = "assign"


class FamilySummary(BaseModel):
    """One family ID in the listing a counselor picks from.

    The listing holds nothing else, because no family's text may reach a
    request that has not selected one.
    """

    family_id: str
