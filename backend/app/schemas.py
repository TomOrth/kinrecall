from typing import Literal

from pydantic import BaseModel

from app.access import Amendment, Document, Person


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: Literal["kinrecall-api"] = "kinrecall-api"
    version: Literal["0.1.0"] = "0.1.0"
    database: Literal["ok", "error"]


class PreviewRequest(BaseModel):
    """The amendment a counselor drops into the running app."""

    amendment_id: str


class FamilyExport(BaseModel):
    """One family's bundle. Built from a scope, so it cannot hold another family."""

    family_id: str
    people: list[Person]
    documents: list[Document]
    amendments: list[Amendment]
