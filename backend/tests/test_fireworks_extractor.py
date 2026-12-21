"""The Fireworks structured-output adapter, exercised offline.

The transport is a fake, so these tests prove the request shape and the
parsing rules without a network call or an API key.
"""

import json

import httpx
import pytest

from app.config import Settings
from app.core.access import resolve_scope
from app.core.review import preview_amendment
from app.extraction import ExtractionDraft, FindingDraft, extract_report
from app.extraction.fireworks import (
    DRAFT_SCHEMA,
    ENDPOINT,
    FINDING_SCHEMA,
    SYSTEM_PROMPT,
    FireworksExtractor,
)
from app.extraction.fixtures import TWO_FINDING_R1, FixtureExtractor
from app.extraction.model import build_extractor
from app.storage.seed_data import DEMO_LABORATORY

F17 = "F17"
R1 = "R1"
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
    "additional_findings": [],
    "additional_findings_status": "",
    "quotes": [R2_TEXT],
    "ambiguity": [],
}

R1_REPLY = {
    "variant_key": "V17",
    "classification": "likely pathogenic",
    "previous_classification": "",
    "revised_classification": "",
    "names_report_id": "",
    "test_result": "",
    "plan": "",
    "stated_reason": "",
    "uncertainty": "",
    "additional_findings": [
        {
            "variant_key": "V22",
            "classification": "likely pathogenic",
            "quotes": [
                (
                    "A second finding V22 in MYH7 is also classified as "
                    "likely pathogenic."
                )
            ],
        }
    ],
    "additional_findings_status": "",
    "quotes": ["Our finding V17 in MYBPC3 is classified as likely pathogenic."],
    "ambiguity": [],
}


def reply(content: object, status_code: int = 200) -> httpx.MockTransport:
    """A transport that returns one chat completion body."""

    def handler(request: httpx.Request) -> httpx.Response:
        """Return one canned JSON completion at the given status code."""
        return httpx.Response(
            status_code,
            json={"choices": [{"message": {"content": json.dumps(content)}}]},
        )

    return httpx.MockTransport(handler)


def adapter(transport: httpx.MockTransport) -> FireworksExtractor:
    """A Fireworks extractor wired to the given mock transport."""
    return FireworksExtractor(
        api_key="test-key",
        model="accounts/fireworks/models/test-model",
        client=httpx.Client(transport=transport),
    )


def test_the_request_uses_fireworks_structured_outputs(session):
    seen: list[httpx.Request] = []
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """Record each request and return the canned R2 reply."""
        seen.append(request)
        bodies.append(json.loads(request.content))
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(R2_REPLY)}}]}
        )

    scope = resolve_scope(session, family_id=F17)
    extractor = adapter(httpx.MockTransport(handler))

    result = extract_report(scope, R2, extractor=extractor)

    assert seen[0].url == ENDPOINT
    assert seen[0].headers["authorization"] == "Bearer test-key"
    body = bodies[0]
    assert body["model"] == "accounts/fireworks/models/test-model"
    assert body["response_format"]["type"] == "json_schema"
    schema = body["response_format"]["json_schema"]["schema"]
    assert schema["required"] == DRAFT_SCHEMA["required"]
    assert schema["properties"]["quotes"]["items"]["enum"] == [R2_TEXT]
    assert "not_tested" not in schema["properties"]["test_result"]["enum"]
    assert body["temperature"] == 0
    messages = {message["role"]: message["content"] for message in body["messages"]}
    assert messages["system"] == SYSTEM_PROMPT
    assert scope.read_document(R2).original_text in messages["user"]
    assert "R2" in messages["user"]
    assert DEMO_LABORATORY in messages["user"], (
        "the trusted laboratory reaches the adapter as context"
    )
    assert "negative" not in SYSTEM_PROMPT, "the prompt carries no expected answer"

    assert result.issues == []
    assert result.event.test_result == "negative"
    assert result.event.evidence[0].quote == R2_TEXT


def test_the_prompt_marks_the_header_as_context_and_the_text_as_quotable(session):
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """Record the request body and return the canned R2 reply."""
        seen.append(json.loads(request.content))
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(R2_REPLY)}}]}
        )

    scope = resolve_scope(session, family_id=F17)
    extract_report(scope, R2, extractor=adapter(httpx.MockTransport(handler)))

    system = seen[0]["messages"][0]["content"]
    user = seen[0]["messages"][1]["content"]
    assert "context only" in system
    assert "never quote it" in system
    assert "Never write placeholder text" in system
    assert user.index("Record ID: R2") < user.index("<document>")
    body = user.split("<document>\n", 1)[1].split("\n</document>", 1)[0]
    assert body == R2_TEXT, "only the stored document sits inside the markers"


def test_placeholder_fields_are_absent_not_claims(session):
    scope = resolve_scope(session, family_id=F17)
    draft = {
        **R2_REPLY,
        "plan": "not stated",
        "stated_reason": "unknown",
        "uncertainty": "n/a",
    }

    result = extract_report(scope, R2, extractor=adapter(reply(draft)))

    assert result.issues == []
    assert result.event is not None
    assert result.event.plan is None
    assert result.event.stated_reason is None
    assert result.event.uncertainty is None


def test_a_blank_field_is_absent_not_empty(session):
    scope = resolve_scope(session, family_id=F17)

    result = extract_report(scope, R2, extractor=adapter(reply(R2_REPLY)))

    assert result.event.classification is None
    assert result.event.plan is None


def test_an_unparseable_reply_is_surfaced_as_an_issue(session):
    scope = resolve_scope(session, family_id=F17)

    def handler(request: httpx.Request) -> httpx.Response:
        """Return a truncated, invalid JSON completion."""
        return httpx.Response(200, json={"choices": [{"message": {"content": "{"}}]})

    result = extract_report(scope, R2, extractor=adapter(httpx.MockTransport(handler)))

    assert result.event is None
    assert [issue.code for issue in result.issues] == ["invalid_response"]
    assert result.issues[0].record_id == R2


def test_a_reply_that_smuggles_identity_is_rejected(session):
    scope = resolve_scope(session, family_id=F17)

    result = extract_report(
        scope,
        R2,
        extractor=adapter(reply({**R2_REPLY, "family_id": "F71"})),
    )

    assert result.event is None
    assert [issue.code for issue in result.issues] == ["invalid_response"]
    assert "extra_forbidden" in result.issues[0].detail


def test_a_failed_request_is_surfaced_as_an_issue(session):
    scope = resolve_scope(session, family_id=F17)

    def handler(request: httpx.Request) -> httpx.Response:
        """Return a 503 error response."""
        return httpx.Response(503, text="unavailable")

    result = extract_report(scope, R2, extractor=adapter(httpx.MockTransport(handler)))

    assert result.event is None
    assert [issue.code for issue in result.issues] == ["invalid_response"]


def test_a_model_error_names_the_status_model_and_reason(session):
    """A 404 says which model was refused and what Fireworks answered."""
    scope = resolve_scope(session, family_id=F17)

    def handler(request: httpx.Request) -> httpx.Response:
        """Return the 404 a missing or inaccessible model produces."""
        return httpx.Response(
            404,
            json={
                "error": {
                    "message": "Model not found, inaccessible, and/or not deployed"
                }
            },
        )

    result = extract_report(scope, R2, extractor=adapter(httpx.MockTransport(handler)))

    assert result.event is None
    assert [issue.code for issue in result.issues] == ["invalid_response"]
    detail = result.issues[0].detail
    assert "HTTP 404" in detail
    assert "accounts/fireworks/models/test-model" in detail
    assert "Model not found, inaccessible, and/or not deployed" in detail
    assert ENDPOINT not in detail


def test_the_schema_requires_every_draft_field():
    assert set(DRAFT_SCHEMA["required"]) == set(ExtractionDraft.model_fields)
    assert set(DRAFT_SCHEMA["properties"]) == set(ExtractionDraft.model_fields)


def test_the_schema_requires_every_finding_field():
    assert set(FINDING_SCHEMA["required"]) == set(FindingDraft.model_fields)
    assert set(FINDING_SCHEMA["properties"]) == set(FindingDraft.model_fields)
    assert FINDING_SCHEMA["additionalProperties"] is False


def test_a_reply_with_a_second_finding_reaches_the_event(session, replace_report):
    replace_report(R1, TWO_FINDING_R1)
    scope = resolve_scope(session, family_id=F17)

    result = extract_report(scope, R1, extractor=adapter(reply(R1_REPLY)))

    assert result.issues == []
    (finding,) = result.event.additional_findings
    assert (finding.variant_key, finding.classification) == (
        "V22",
        "likely pathogenic",
    )
    assert result.event.additional_findings_status == "reported"
    assert result.event.variant_key == "V17", "the primary finding is unchanged"


def test_a_reply_cannot_assert_a_status_the_domain_does_not_accept(session):
    """`reported` is what a finding list means, not a value a reply may set."""
    scope = resolve_scope(session, family_id=F17)
    claimed = {**R2_REPLY, "additional_findings_status": "reported"}

    result = extract_report(scope, R2, extractor=adapter(reply(claimed)))

    assert result.event is None
    assert [issue.code for issue in result.issues] == ["invalid_response"]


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


def test_a_live_adapter_without_a_key_is_refused_at_configuration(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("KINRECALL_FIREWORKS_API_KEY", raising=False)

    with pytest.raises(ValueError):
        Settings(extraction_adapter="fireworks")


def test_close_releases_the_client_the_adapter_owns(session):
    scope = resolve_scope(session, family_id=F17)
    extractor = FireworksExtractor(api_key="key", model="model")

    extractor.close()

    with pytest.raises(RuntimeError):
        extract_report(scope, R2, extractor=extractor)


def test_close_leaves_an_injected_client_open(session):
    scope = resolve_scope(session, family_id=F17)
    extractor = adapter(reply(R2_REPLY))

    extractor.close()

    assert extract_report(scope, R2, extractor=extractor).issues == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Targeted testing for V17 was declined.", "not_tested"),
        ("No test on file for V17.", None),
        ("The family remembers a normal test for V17.", None),
    ],
)
def test_unperformed_testing_requires_explicit_evidence(session, replace_report, text, expected):
    replace_report(R2, text)
    scope = resolve_scope(session, family_id=F17)
    response = {**R2_REPLY, "test_result": "not_tested", "quotes": [text]}
    result = extract_report(scope, R2, extractor=adapter(reply(response)))
    assert result.event.test_result == expected
    assert [i.code for i in result.issues] == ([] if expected else ["missing_field"])


def test_partial_live_plans_are_visible_on_the_affected_relative(session):
    class Incomplete(FixtureExtractor):
        def extract(self, source):
            draft = super().extract(source)
            if source.record_id == "R3":
                return draft.model_copy(update={"plan": "Discharged from surveillance"})
            if source.record_id == "R5":
                return draft.model_copy(update={"plan": None, "variant_key": None})
            return draft

    preview = preview_amendment(
        resolve_scope(session, family_id=F17), amendment_id="A1", extractor=Incomplete()
    )
    maya, eli, jo = preview.reviews
    assert maya.route == eli.route == "manual_review"
    assert maya.citations == ["R3"]
    assert any(i.code == "unsupported_claim" and i.field == "plan" for i in maya.issues)
    assert eli.citations == ["R5"]
    assert any(i.code == "missing_field" and i.field == "plan" for i in eli.issues)
    assert jo.route == "missing_evidence" and not jo.issues


def test_live_sentence_selections_route_the_whole_family(session):
    """Replay the shape of the live model's successful sentence selections."""
    scope = resolve_scope(session, family_id=F17)
    fields = {
        "A1": dict(variant_key="V17", names_report_id="R1",
                   previous_classification="likely pathogenic",
                   revised_classification="variant of uncertain significance"),
        "R1": dict(variant_key="V17", classification="likely pathogenic",
                   additional_findings_status="none_documented"),
        "R2": dict(variant_key="V17", test_result="negative"),
        "R3": dict(variant_key="V17", plan=0, stated_reason=0),
        "R4": dict(variant_key="V17", test_result="negative", plan=1, stated_reason=0),
        "R5": dict(plan=0),
        "R6": dict(plan=1, uncertainty=0),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        header = body["messages"][1]["content"]
        record = header.split("Record ID: ")[1].splitlines()[0]
        props = body["response_format"]["json_schema"]["schema"]["properties"]
        sentences = props["quotes"]["items"]["enum"]
        text = scope.read_record(record).text
        assert all(sentence in text for sentence in sentences)
        draft = {name: [] if spec["type"] == "array" else "" for name, spec in props.items()}
        draft["quotes"] = sentences
        for name, value in fields[record].items():
            if isinstance(value, int):
                value = sentences[value]
            if "enum" in props[name]:
                assert value in props[name]["enum"]
            draft[name] = value
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(draft)}}]}
        )

    preview = preview_amendment(
        scope, amendment_id="A1", extractor=adapter(httpx.MockTransport(handler))
    )
    assert not preview.issues
    assert [(r.person_id, r.route, r.issues) for r in preview.reviews] == [
        ("F17-P2", "review_discharge", []),
        ("F17-P3", "reconcile_active", []),
        ("F17-P4", "missing_evidence", []),
    ]
