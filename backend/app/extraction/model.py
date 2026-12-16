"""The model boundary, scoped to one family.

A model request is built from a `FamilyScope`, never from a bare connection,
so the text a model sees has already passed the family check. `RecordingModel`
is the offline stub: it records every request it receives, which is how the
tests prove that F17 input never carries F71 text.

Structured extraction lives in `app.extraction` and its adapters. `build_extractor`
picks one from settings, so a demo and a live run differ by configuration and
not by code path. The isolation boundary stays this shape.
"""

from typing import Protocol

from pydantic import BaseModel

from app.config import Settings
from app.core.access import FamilyScope
from app.extraction import Extractor
from app.extraction.fireworks import FireworksExtractor
from app.extraction.fixtures import FixtureExtractor


class ModelRequest(BaseModel):
    """One family-scoped prompt sent to a model client.

    Attributes:
        purpose: What the call is for, such as `document_extraction`.
        family_id: The family whose authorized text the prompt contains.
        prompt: The complete prompt text.
    """

    purpose: str
    family_id: str
    prompt: str


class ModelResponse(BaseModel):
    """The raw text a model client returned.

    Attributes:
        text: Model output, parsed by the caller.
    """

    text: str


class ModelClient(Protocol):
    """Anything that completes a family-scoped model request."""

    def complete(self, request: ModelRequest) -> ModelResponse:
        """Complete one request and return the model's reply.

        Args:
            request: The family-scoped prompt to send.

        Returns:
            The model's text response.
        """
        ...


class RecordingModel:
    """Offline stub that keeps every request it was given."""

    def __init__(self, response: str = "offline fixture response") -> None:
        self.requests: list[ModelRequest] = []
        self._response = response

    def complete(self, request: ModelRequest) -> ModelResponse:
        """Record the request and return the fixed stub response.

        Args:
            request: The request to record.

        Returns:
            The configured stub response.
        """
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


def build_extractor(settings: Settings) -> Extractor:
    """Pick the document adapter. `auto` uses Fireworks only with a key set."""
    if settings.extraction_adapter == "fixture":
        return FixtureExtractor()
    if settings.fireworks_api_key:
        return FireworksExtractor(
            api_key=settings.fireworks_api_key, model=settings.fireworks_model
        )
    return FixtureExtractor()
