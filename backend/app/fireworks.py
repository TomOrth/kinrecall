"""Fireworks structured outputs as one document adapter.

The request pins the draft shape with a JSON schema, so a reply either parses
into `ExtractionDraft` or raises `ExtractionAdapterError`. Nothing else
reaches the pipeline, and the pipeline turns that error into an issue a
counselor can read. The prompt carries one authorized document and no
expected answer.
"""

import json

import httpx

from app.extraction import ExtractionAdapterError, ExtractionDraft, ExtractionInput

ENDPOINT = "https://api.fireworks.ai/inference/v1/chat/completions"

SYSTEM_PROMPT = (
    "You extract typed facts from one synthetic HCM clinic document. "
    "Quote the document exactly, character for character, and quote the "
    "exact words that state each claim you return. "
    "Leave a field empty when the document does not state it. "
    "Never infer a diagnosis, a plan or a reason the document does not state. "
    "List a reading the document leaves open under ambiguity."
)

#: The claim fields a reply may carry. The schema derives from this tuple, so
#: a new field cannot be left out of `required`.
_DRAFT_FIELDS = (
    "variant_key",
    "classification",
    "previous_classification",
    "revised_classification",
    "names_report_id",
    "plan",
    "stated_reason",
    "uncertainty",
)

DRAFT_SCHEMA = {
    "type": "object",
    "properties": {
        **{name: {"type": "string"} for name in _DRAFT_FIELDS},
        "test_result": {
            "type": "string",
            "enum": ["", "positive", "negative", "not_tested"],
        },
        "quotes": {"type": "array", "items": {"type": "string"}},
        "ambiguity": {"type": "array", "items": {"type": "string"}},
    },
    "required": [*_DRAFT_FIELDS, "test_result", "quotes", "ambiguity"],
    "additionalProperties": False,
}


def user_prompt(source: ExtractionInput) -> str:
    """The one document a reply describes."""
    return (
        f"Record {source.record_id} ({source.document_type}, "
        f"{source.document_date.isoformat()}).\n{source.text}"
    )


class FireworksExtractor:
    """Adapter for a Fireworks chat completion constrained to `DRAFT_SCHEMA`."""

    name = "fireworks_structured_outputs"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        client: httpx.Client | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.model = model
        self._api_key = api_key
        self._client = client or httpx.Client(timeout=timeout)

    def extract(self, source: ExtractionInput) -> ExtractionDraft:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt(source)},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "kinrecall_document_facts",
                    "schema": DRAFT_SCHEMA,
                },
            },
            "temperature": 0,
        }
        try:
            response = self._client.post(
                ENDPOINT,
                json=body,
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            return ExtractionDraft.model_validate(json.loads(content))
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
            raise ExtractionAdapterError(
                f"{source.record_id}: {type(error).__name__}: {error}"
            ) from error
