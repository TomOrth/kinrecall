from typing import Literal

from pydantic import BaseModel, Field

from app.routes import Route
from app.tasks import ReviewDecision


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: Literal["kinrecall-api"] = "kinrecall-api"
    version: Literal["0.1.0"] = "0.1.0"
    database: Literal["ok", "error"]


class PreviewRequest(BaseModel):
    """The amendment a counselor drops into the running app.

    `version_id` targets one appended wording of the amendment; None previews
    the latest. A preview never appends a version itself.
    """

    amendment_id: str
    version_id: int | None = None


class TextRequest(BaseModel):
    """The text a counselor loaded. A blank record states nothing."""

    text: str = Field(min_length=1)


class AssignmentRequest(BaseModel):
    """One explicit human decision. A preview never becomes a task without one."""

    amendment_id: str
    person_id: str
    review_type: Route
    #: The counselor who made the decision, and who now owns the work.
    reviewer: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    decision: ReviewDecision = "assign"


class FamilySummary(BaseModel):
    """One family ID in the listing a counselor picks from.

    The listing holds nothing else, because no family's text may reach a
    request that has not selected one.
    """

    family_id: str
