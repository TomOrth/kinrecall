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
    "The user message gives a short record header and then the document "
    "text inside <document> tags. The header is context only: never quote "
    "it and never take a claim or a record ID from it. "
    "Quote only exact substrings of the document text, character for "
    "character, and quote the exact words that state each claim you return. "
    "Leave a field as an empty string when the document does not state it. "
    "Never write placeholder text such as 'not stated', 'unknown' or 'n/a'. "
    "variant_key is the finding identifier exactly as the document writes it. "
    "names_report_id is the report ID the document itself names, never the "
    "amendment's own ID. "
    "test_result is only the test outcome the document explicitly states for "
    "the named finding; leave it empty when the document states none. "
    "Never infer a diagnosis, a plan or a reason the document does not state. "
    "List any further finding the document reports under additional_findings, "
    "each with its own quote and the classification the document gives it. "
    "Set additional_findings_status to none_documented only when the document "
    "says no further causal finding was reported, and quote that sentence. "
    "Leave it empty when the document is silent about further findings. "
    "List under ambiguity only a genuine competing reading of a fact the "
    "document does state, never missing detail, normal wording or commentary."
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

#: One further finding. Its quotes are separate from the pooled list, so a
#: finding cannot borrow the primary finding's evidence.
FINDING_SCHEMA = {
    "type": "object",
    "properties": {
        "variant_key": {"type": "string"},
        "classification": {"type": "string"},
        "quotes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["variant_key", "classification", "quotes"],
    "additionalProperties": False,
}

#: Field hints the structured-output model sees next to the schema.
_FIELD_DESCRIPTIONS = {
    "variant_key": "Finding identifier exactly as written in the document text.",
    "names_report_id": (
        "Report ID the document text names, never the amendment's own ID."
    ),
}

DRAFT_SCHEMA = {
    "type": "object",
    "properties": {
        **{
            name: {
                "type": "string",
                **(
                    {"description": _FIELD_DESCRIPTIONS[name]}
                    if name in _FIELD_DESCRIPTIONS
                    else {}
                ),
            }
            for name in _DRAFT_FIELDS
        },
        "test_result": {
            "type": "string",
            "enum": ["", "positive", "negative", "not_tested"],
            "description": (
                "Only the test outcome the document explicitly states; "
                "empty when none."
            ),
        },
        "additional_findings": {
            "type": "array",
            "items": FINDING_SCHEMA,
        },
        "additional_findings_status": {
            "type": "string",
            "enum": ["", "none_documented", "ambiguous"],
        },
        "quotes": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Exact substrings of the document text only.",
        },
        "ambiguity": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Only genuine competing readings of a stated fact.",
        },
    },
    "required": [
        *_DRAFT_FIELDS,
        "test_result",
        "additional_findings",
        "additional_findings_status",
        "quotes",
        "ambiguity",
    ],
    "additionalProperties": False,
}


def user_prompt(source: ExtractionInput) -> str:
    """The one document a reply describes, with the laboratory that issued it."""
    laboratory = source.laboratory_id or "not recorded"
    header = (
        "Record header (context only, not quotable):\n"
        f"Record ID: {source.record_id}\n"
        f"Document type: {source.document_type}\n"
        f"Document date: {source.document_date.isoformat()}\n"
        f"Issuing laboratory: {laboratory}"
    )
    return (
        f"{header}\n\n"
        "Document text (quote only from this section):\n"
        "<document>\n"
        f"{source.text}\n"
        "</document>"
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
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout)

    def close(self) -> None:
        """Release the connection pool this adapter opened, if it owns one."""
        if self._owns_client:
            self._client.close()

    def extract(self, source: ExtractionInput) -> ExtractionDraft:
        """Run one structured-output completion and validate the draft.

        Args:
            source: The document text and metadata to extract from.

        Returns:
            The validated extraction draft.

        Raises:
            ExtractionAdapterError: The HTTP call or response parsing failed.
        """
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
            if response.is_error:
                raise ExtractionAdapterError(
                    f"{source.record_id}: {_http_failure(response, self.model)}"
                )
            content = response.json()["choices"][0]["message"]["content"]
            return ExtractionDraft.model_validate(json.loads(content))
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
            raise ExtractionAdapterError(
                f"{source.record_id}: {type(error).__name__}: {error}"
            ) from error


def _http_failure(response: httpx.Response, model: str) -> str:
    """The reason Fireworks gave for a rejected request, without the request URL.

    Args:
        response: The failed HTTP response.
        model: The model slug the request named.

    Returns:
        One sentence naming the status, model and reason for the refusal.
    """
    message = ""
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            message = error["message"]
        elif isinstance(error, str):
            message = error
    if not message:
        message = response.text.strip() or response.reason_phrase
    return (
        f"Fireworks returned HTTP {response.status_code} for model {model}: "
        f"{message[:300]}"
    )
