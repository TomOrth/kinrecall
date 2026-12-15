from typing import Literal

from pydantic import BaseModel, Field

from app.access import Amendment, Document, Person
from app.routes import Route
from app.tasks import ReviewDecision


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: Literal["kinrecall-api"] = "kinrecall-api"
    version: Literal["0.1.0"] = "0.1.0"
    database: Literal["ok", "error"]


class PreviewRequest(BaseModel):
    """The amendment a counselor drops into the running app."""

    amendment_id: str


class AmendmentTextRequest(BaseModel):
    """The amendment text a counselor pasted. Blank text is not an amendment."""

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


class FamilyExport(BaseModel):
    """One family's bundle. Built from a scope, so it cannot hold another family."""

    family_id: str
    people: list[Person]
    documents: list[Document]
    amendments: list[Amendment]
