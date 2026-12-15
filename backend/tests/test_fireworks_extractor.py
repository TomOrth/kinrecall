"""The Fireworks structured-output adapter, exercised offline.

The transport is a fake, so these tests prove the request shape and the
parsing rules without a network call or an API key.
"""

import json

import httpx
import pytest

from app.access import resolve_scope
from app.config import Settings
from app.extraction import ExtractionDraft, extract_report
from app.extraction_fixtures import FixtureExtractor
from app.fireworks import DRAFT_SCHEMA, ENDPOINT, FireworksExtractor, SYSTEM_PROMPT
from app.model import build_extractor

F17 = "F17"
R2 = "R2"
R2_TEXT = "Targeted familial analysis for V17 was negative."
R2_REPLY = {
    "variant_key": "V17",
    "classification": "",
    "previous_classification": "",
    "revised_classification": "",
    "names_report_id": "",
    "test_result": "negative",
    "plan": "",
    "stated_reason": "",
    "uncertainty": "",
    "quotes": [R2_TEXT],
    "ambiguity": [],
}


def reply(content: object, status_code: int = 200) -> httpx.MockTransport:
    """A transport that returns one chat completion body."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code,
            json={"choices": [{"message": {"content": json.dumps(content)}}]},
        )

    return httpx.MockTransport(handler)


def adapter(transport: httpx.MockTransport) -> FireworksExtractor:
    return FireworksExtractor(
        api_key="test-key",
        model="accounts/fireworks/models/test-model",
        client=httpx.Client(transport=transport),
    )


def test_the_request_uses_fireworks_structured_outputs(connection):
    seen: list[httpx.Request] = []
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        bodies.append(json.loads(request.content))
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(R2_REPLY)}}]}
        )

    scope = resolve_scope(connection, family_id=F17)
    extractor = adapter(httpx.MockTransport(handler))

    result = extract_report(scope, R2, extractor=extractor)

    assert seen[0].url == ENDPOINT
    assert seen[0].headers["authorization"] == "Bearer test-key"
    body = bodies[0]
    assert body["model"] == "accounts/fireworks/models/test-model"
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["schema"] == DRAFT_SCHEMA
    assert body["temperature"] == 0
    messages = {message["role"]: message["content"] for message in body["messages"]}
    assert messages["system"] == SYSTEM_PROMPT
    assert scope.read_document(R2).original_text in messages["user"]
    assert "R2" in messages["user"]
    assert "negative" not in SYSTEM_PROMPT, "the prompt carries no expected answer"

    assert result.issues == []
    assert result.event.test_result == "negative"
    assert result.event.evidence[0].quote == R2_TEXT


def test_a_blank_field_is_absent_not_empty(connection):
    scope = resolve_scope(connection, family_id=F17)

    result = extract_report(scope, R2, extractor=adapter(reply(R2_REPLY)))

    assert result.event.classification is None
    assert result.event.plan is None


def test_an_unparseable_reply_is_surfaced_as_an_issue(connection):
    scope = resolve_scope(connection, family_id=F17)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "{"}}]})

    result = extract_report(
        scope, R2, extractor=adapter(httpx.MockTransport(handler))
    )

    assert result.event is None
    assert [issue.code for issue in result.issues] == ["invalid_response"]
    assert result.issues[0].record_id == R2


def test_a_reply_that_smuggles_identity_is_rejected(connection):
    scope = resolve_scope(connection, family_id=F17)

    result = extract_report(
        scope,
        R2,
        extractor=adapter(reply({**R2_REPLY, "family_id": "F71"})),
    )

    assert result.event is None
    assert [issue.code for issue in result.issues] == ["invalid_response"]
    assert "extra_forbidden" in result.issues[0].detail


def test_a_failed_request_is_surfaced_as_an_issue(connection):
    scope = resolve_scope(connection, family_id=F17)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="unavailable")

    result = extract_report(
        scope, R2, extractor=adapter(httpx.MockTransport(handler))
    )

    assert result.event is None
    assert [issue.code for issue in result.issues] == ["invalid_response"]


def test_the_schema_requires_every_draft_field():
    assert set(DRAFT_SCHEMA["required"]) == set(ExtractionDraft.model_fields)
    assert set(DRAFT_SCHEMA["properties"]) == set(ExtractionDraft.model_fields)


def test_the_adapter_is_chosen_by_configuration(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("KINRECALL_FIREWORKS_API_KEY", raising=False)

    assert isinstance(build_extractor(Settings()), FixtureExtractor)
    assert isinstance(
        build_extractor(Settings(fireworks_api_key="key")), FireworksExtractor
    )
    assert isinstance(
        build_extractor(
            Settings(extraction_adapter="fixture", fireworks_api_key="key")
        ),
        FixtureExtractor,
    )
    with pytest.raises(ValueError):
        build_extractor(Settings(extraction_adapter="fireworks"))
