"""The model boundary, scoped to one family.

A model request is built from a `FamilyScope`, never from a bare connection,
so the text a model sees has already passed the family check. `RecordingModel`
is the offline stub: it records every request it receives, which is how the
tests prove that F17 input never carries F71 text.

Structured extraction lands in #5. It fills in `build_document_request` and
replaces the stub's canned response; the isolation boundary stays this shape.
"""

from typing import Protocol

from pydantic import BaseModel

from app.access import FamilyScope


class ModelRequest(BaseModel):
    purpose: str
    family_id: str
    prompt: str


class ModelResponse(BaseModel):
    text: str


class ModelClient(Protocol):
    def complete(self, request: ModelRequest) -> ModelResponse: ...


class RecordingModel:
    """Offline stub that keeps every request it was given."""

    def __init__(self, response: str = "offline fixture response") -> None:
        self.requests: list[ModelRequest] = []
        self._response = response

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(text=self._response)


def build_document_request(
    scope: FamilyScope, document_id: str, *, purpose: str = "document_extraction"
) -> ModelRequest:
    """Build one model request from one authorized document."""
    document = scope.read_document(document_id)
    prompt = (
        f"Document {document.document_id} ({document.document_type}, "
        f"{document.document_date.isoformat()}).\n{document.original_text}"
    )
    return ModelRequest(purpose=purpose, family_id=scope.family_id, prompt=prompt)
