"""The single model call comparator, exercised against a fake transport."""

import json

import httpx
import pytest

from app.eval.archive import EvalCase
from app.eval.model import (
    ENDPOINT,
    ROUTE_SCHEMA,
    ROUTES,
    SYSTEM_PROMPT,
    FireworksRouteModel,
    ModelPricing,
    ModelReplyError,
    parse_route_reply,
    user_prompt,
)

CASE = EvalCase.model_validate(
    {
        "case_id": "CASE-SECRET-9",
        "family_id": "FAM-SECRET-9",
        "index_person": "PI",
        "relatives": [
            {"person_id": "P1", "relationship": "adult child"},
            {"person_id": "P2", "relationship": "adult child"},
        ],
        "documents": [
            {
                "doc_id": "D1",
                "person_id": "PI",
                "date": "2019-01-01",
                "kind": "report",
                "text": "Single familial finding MYBPC3 MOCK-6001 classified as likely pathogenic.",
            },
            {
                "doc_id": "D2",
                "person_id": "PI",
                "date": "2026-01-01",
                "kind": "amendment",
                "text": "We revise report D1. MYBPC3 MOCK-6001 changed from likely pathogenic to uncertain significance.",
            },
            {
                "doc_id": "D3",
                "person_id": "P1",
                "date": "2020-01-01",
                "kind": "record",
                "text": "MYBPC3 MOCK-6001 was not detected. Routine HCM screening ended on that basis.",
            },
            {
                "doc_id": "D4",
                "person_id": "P2",
                "date": "2020-01-01",
                "kind": "record",
                "text": "Echocardiogram normal. No molecular test available.",
            },
        ],
    }
)

REPLY = {
    "routes": [
        {"person_id": "P1", "route": "review_discharge", "evidence": ["D1", "D3", "D2"]},
        {"person_id": "P2", "route": "missing_evidence", "evidence": ["D4", "D2"]},
    ]
}


def transport(content: object, status_code: int = 200, usage: dict | None = None):
    """A mock HTTP transport that returns one JSON reply body."""
    def handler(request: httpx.Request) -> httpx.Response:
        """Return the canned completion response."""
        body: dict = {
            "choices": [{"message": {"content": json.dumps(content)}}],
        }
        if usage is not None:
            body["usage"] = usage
        return httpx.Response(status_code, json=body)

    return httpx.MockTransport(handler)


def adapter(mock: httpx.MockTransport) -> FireworksRouteModel:
    """A route model wired to the given mock transport."""
    return FireworksRouteModel(
        api_key="test-key",
        model="accounts/fireworks/models/test-model",
        client=httpx.Client(transport=mock),
        prompt_variant="control",
    )


def test_prompt_excludes_case_and_family_ids_and_carries_roster_and_documents():
    prompt = user_prompt(CASE)

    assert "CASE-SECRET-9" not in prompt
    assert "FAM-SECRET-9" not in prompt
    assert "Index person: PI" in prompt
    assert "Listed adult children: P1, P2" in prompt
    for text in (
        "Single familial finding MYBPC3 MOCK-6001",
        "We revise report D1",
        "was not detected",
        "Echocardiogram normal",
    ):
        assert text in prompt
    assert "D1" in prompt and "D4" in prompt


def test_system_prompt_and_schema_carry_the_five_routes_and_evidence():
    for route in ROUTES:
        assert route in SYSTEM_PROMPT
    schema = ROUTE_SCHEMA["properties"]["routes"]["items"]
    assert schema["properties"]["route"]["enum"] == list(ROUTES)
    assert schema["required"] == ["person_id", "route", "evidence"]
    assert "answer" not in SYSTEM_PROMPT.lower()


def test_one_call_returns_typed_routes_and_usage():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """Assert the request headers and record the request body."""
        assert request.url == ENDPOINT
        assert request.headers["authorization"] == "Bearer test-key"
        seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(REPLY)}}],
                "usage": {
                    "prompt_tokens": 120,
                    "completion_tokens": 30,
                    "total_tokens": 150,
                },
            },
        )

    result = adapter(httpx.MockTransport(handler)).route(CASE)

    assert len(seen) == 1
    body = seen[0]
    assert body["model"] == "accounts/fireworks/models/test-model"
    assert body["response_format"]["json_schema"]["schema"] == ROUTE_SCHEMA
    assert body["temperature"] == 0
    messages = {message["role"]: message["content"] for message in body["messages"]}
    assert messages["system"] == SYSTEM_PROMPT
    assert "CASE-SECRET-9" not in messages["user"]
    assert "FAM-SECRET-9" not in messages["user"]
    assert result.error is None
    assert [row.route for row in result.predictions] == [
        "review_discharge",
        "missing_evidence",
    ]
    assert result.predictions[0].evidence == ["D1", "D3", "D2"]
    assert (result.prompt_tokens, result.completion_tokens, result.total_tokens) == (
        120,
        30,
        150,
    )
    assert result.latency_ms >= 0


def test_a_reply_missing_a_child_is_an_error_with_fallback_rows():
    partial = {"routes": [REPLY["routes"][0]]}
    result = adapter(transport(partial)).route(CASE)

    assert result.error is not None
    assert "missing" in result.error
    assert [(row.person_id, row.route, row.evidence) for row in result.predictions] == [
        ("P1", "missing_evidence", []),
        ("P2", "missing_evidence", []),
    ]


def test_a_reply_for_the_parent_is_an_error():
    with_parent = {
        "routes": [
            *REPLY["routes"],
            {"person_id": "PI", "route": "outside_trigger", "evidence": ["D1"]},
        ]
    }
    with pytest.raises(ModelReplyError):
        parse_route_reply(CASE, json.dumps(with_parent))


def test_a_citation_to_a_siblings_document_is_an_error():
    stray = {
        "routes": [
            {"person_id": "P1", "route": "review_discharge", "evidence": ["D4"]},
            {"person_id": "P2", "route": "missing_evidence", "evidence": []},
        ]
    }
    with pytest.raises(ModelReplyError, match="outside the index person"):
        parse_route_reply(CASE, json.dumps(stray))


def test_an_unknown_route_is_an_error():
    bad = {
        "routes": [
            {"person_id": "P1", "route": "escalate", "evidence": []},
            {"person_id": "P2", "route": "missing_evidence", "evidence": []},
        ]
    }
    with pytest.raises(ModelReplyError):
        parse_route_reply(CASE, json.dumps(bad))


def test_an_http_error_keeps_the_error_and_fallback_rows():
    result = adapter(transport({}, status_code=500)).route(CASE)

    assert result.error is not None
    assert result.prompt_tokens is None
    assert all(row.route == "missing_evidence" for row in result.predictions)


def test_pricing_computes_cost_and_refuses_missing_tokens():
    pricing = ModelPricing(input_usd_per_mtok=1.0, output_usd_per_mtok=2.0)

    assert pricing.cost_usd(1_000, 500) == pytest.approx(0.002)
    assert pricing.cost_usd(None, 500) is None


def test_grouped_prompt_separates_index_and_child_documents_and_keeps_ids_out():
    from app.eval.model import GROUPED_SYSTEM_PROMPT, user_prompt

    prompt = user_prompt(CASE, "grouped")

    assert "CASE-SECRET-9" not in prompt
    assert "FAM-SECRET-9" not in prompt
    shared_at = prompt.index("Shared index person documents in date order:")
    child_at = prompt.index("Child P1 documents in date order:")
    p2_at = prompt.index("Child P2 documents in date order:")
    assert shared_at < child_at < p2_at
    shared = prompt[shared_at:child_at]
    child_one = prompt[child_at:p2_at]
    child_two = prompt[p2_at:]
    assert "D1" in shared and "D2" in shared
    assert "D3" not in shared and "D4" not in shared
    assert "D3" in child_one and "D1" not in child_one and "D4" not in child_one
    assert "D4" in child_two and "D3" not in child_two
    for route in ROUTES:
        assert route in GROUPED_SYSTEM_PROMPT
    assert "Apply these checks in order" in GROUPED_SYSTEM_PROMPT


def test_grouped_request_uses_the_grouped_prompt():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """Record the request body and return the canned reply."""
        seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(REPLY)}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        )

    model = FireworksRouteModel(
        api_key="test-key",
        model="accounts/fireworks/models/test-model",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        prompt_variant="grouped",
        reasoning_effort="low",
    )
    model.route(CASE)

    messages = {message["role"]: message["content"] for message in seen[0]["messages"]}
    assert "Apply these checks in order" in messages["system"]
    assert "Shared index person documents in date order:" in messages["user"]
    assert seen[0]["reasoning_effort"] == "low"


def test_an_unknown_prompt_variant_is_refused():
    with pytest.raises(ValueError):
        user_prompt(CASE, "unknown")
    with pytest.raises(ValueError):
        FireworksRouteModel(
            api_key="test-key", model="test", prompt_variant="unknown"
        )


def test_the_default_prompt_variant_is_grouped():
    from app.eval.model import DEFAULT_PROMPT_VARIANT

    assert DEFAULT_PROMPT_VARIANT == "grouped"
    model = FireworksRouteModel(api_key="test-key", model="test-model")
    assert model.prompt_variant == "grouped"
