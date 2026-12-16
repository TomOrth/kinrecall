"""Single model call comparator for the eval archive.

One Fireworks chat completion routes one isolated synthetic family case. The
prompt carries the same family-scoped documents, roster and five-route schema
the full workflow reads, and no answer key, case ID or family ID. The reply is
parsed at the boundary: every listed child must get exactly one route, and
every cited document must belong to the index person or that child.

A failed call or an unusable reply becomes an explicit error plus a
`missing_evidence` fallback row, so the archive scorer still sees one row per
child and the error stays visible in the comparison report.
"""

import json
import time
from dataclasses import dataclass
from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from app.eval.archive import EvalCase, EvalDocument
from app.eval.benchmark import (
    NO_ROUTE_FALLBACK,
    EvalRoute,
    Prediction,
    in_scope_citations,
)

ENDPOINT = "https://api.fireworks.ai/inference/v1/chat/completions"

#: The archive's five routes, in the order its README lists them.
ROUTES: tuple[EvalRoute, ...] = (
    "review_discharge",
    "reconcile_active",
    "missing_evidence",
    "manual_review",
    "outside_trigger",
)

#: The route definitions the archive README gives, and nothing about the case.
SYSTEM_PROMPT = (
    "You route synthetic HCM family records for a review worklist. Read the "
    "original report, the newest incoming document and the relatives' notes in "
    "date order. For each listed adult child select exactly one route. Do not "
    "output a route for the index person.\n\n"
    "Routes:\n"
    "- outside_trigger: unless the issuing lab actually revises the same "
    "original report and exact familial finding from likely pathogenic or "
    "pathogenic to uncertain, likely benign or benign. The incoming document "
    "type alone is insufficient. This category only excludes this particular "
    "discharge audit.\n"
    "- manual_review: conflicting, withdrawn or misidentified test results.\n"
    "- reconcile_active: ongoing HCM surveillance is documented, including "
    "when a later plan supersedes an earlier discharge.\n"
    "- review_discharge: a negative familial test for this exact finding "
    "explicitly led to stopping routine HCM surveillance and no later active "
    "plan is documented.\n"
    "- missing_evidence: otherwise. A normal scan, discharge from a different "
    "service, a sibling's result or a hypothetical decision is insufficient.\n\n"
    "Return one JSON object with a routes array, one entry per listed adult "
    "child. Each entry has person_id, route and evidence. Evidence is document "
    "IDs from the index person's records and that child's own records that "
    "support the route. Never cite another relative's document. Never infer a "
    "relationship from a shared name, gene or variant. The records are "
    "synthetic and fictional."
)

#: The grouped prompt keeps the same route schema and adds an ordered checklist
#: and a per-child document layout. The route definitions are unchanged.
GROUPED_SYSTEM_PROMPT = SYSTEM_PROMPT + (
    "\n\nApply these checks in order for each child and stop at the first that "
    "answers:\n"
    "1. outside_trigger: use it when the issuing lab does not revise the same "
    "original report and exact familial finding from likely pathogenic or "
    "pathogenic to uncertain, likely benign or benign. Check this for the whole "
    "case before reading any child.\n"
    "2. manual_review: conflicting, withdrawn or misidentified test results.\n"
    "3. reconcile_active: ongoing HCM surveillance is documented, including "
    "when a later plan supersedes an earlier discharge.\n"
    "4. review_discharge: a negative familial test for this exact finding "
    "explicitly led to stopping routine HCM surveillance and no later active "
    "plan is documented.\n"
    "5. missing_evidence: otherwise.\n"
    "The index person's records are shared by every child. A child's route and "
    "evidence come only from the shared records and that child's own records, "
    "never from a sibling's records."
)

PROMPT_VARIANTS = ("control", "grouped")

#: Chosen on dev by the 2x2 bakeoff in `app.eval.model_bakeoff`.
DEFAULT_PROMPT_VARIANT = "grouped"

#: The reply shape the model call is constrained to. One route per child.
ROUTE_SCHEMA = {
    "type": "object",
    "properties": {
        "routes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "person_id": {"type": "string"},
                    "route": {"type": "string", "enum": list(ROUTES)},
                    "evidence": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["person_id", "route", "evidence"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["routes"],
    "additionalProperties": False,
}


class ModelReplyError(ValueError):
    """The reply cannot be turned into one prediction per listed child."""


class RouteReplyRow(BaseModel):
    """One child's route and cited document IDs from a model reply."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    person_id: str
    route: EvalRoute
    evidence: tuple[str, ...]


class RouteReply(BaseModel):
    """The full route reply schema: one row per listed child."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    routes: tuple[RouteReplyRow, ...]


@dataclass(frozen=True)
class ModelPricing:
    """Published per-token price, when one is configured."""

    input_usd_per_mtok: float
    output_usd_per_mtok: float

    def cost_usd(
        self, prompt_tokens: int | None, completion_tokens: int | None
    ) -> float | None:
        """Compute the call's cost from its token counts.

        Args:
            prompt_tokens: Input token count, or None when unavailable.
            completion_tokens: Output token count, or None when unavailable.

        Returns:
            Cost in US dollars, or None when either count is unavailable.
        """
        if prompt_tokens is None or completion_tokens is None:
            return None
        return (
            prompt_tokens * self.input_usd_per_mtok
            + completion_tokens * self.output_usd_per_mtok
        ) / 1_000_000


@dataclass(frozen=True)
class ModelCallResult:
    """One case's route rows plus what the call cost to make."""

    predictions: tuple[Prediction, ...]
    error: str | None
    latency_ms: float
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    raw_content: str | None = None


class RouteModel(Protocol):
    """One model call per case, returning typed route predictions."""

    name: str

    def route(self, case: EvalCase) -> ModelCallResult:
        """Return one case's route rows for this model.

        Args:
            case: The eval case to route.

        Returns:
            The call result with predictions, timing and any error.
        """
        ...


def _ordered_documents(case: EvalCase) -> list[EvalDocument]:
    """The case's documents in date then document-ID order.

    Args:
        case: The eval case whose documents to sort.

    Returns:
        A new list ordered for prompts.
    """
    return sorted(case.documents, key=lambda doc: (doc.date, doc.doc_id))


def system_prompt(variant: str = "control") -> str:
    """The system prompt for one named prompt variant."""
    if variant == "control":
        return SYSTEM_PROMPT
    if variant == "grouped":
        return GROUPED_SYSTEM_PROMPT
    raise ValueError(f"unknown prompt variant: {variant}")


def user_prompt(case: EvalCase, variant: str = "control") -> str:
    """The case's family-scoped inputs, without case or family identifiers."""
    if variant == "grouped":
        return _grouped_user_prompt(case)
    if variant != "control":
        raise ValueError(f"unknown prompt variant: {variant}")
    relatives = ", ".join(relative.person_id for relative in case.relatives)
    lines = [
        f"Index person: {case.index_person}",
        f"Listed adult children: {relatives}",
        "Documents in date order:",
    ]
    for document in _ordered_documents(case):
        lines.append(
            f"[doc_id={document.doc_id} | person={document.person_id} | "
            f"date={document.date.isoformat()} | kind={document.kind}]"
        )
        lines.append(document.text)
    return "\n".join(lines)


def _grouped_user_prompt(case: EvalCase) -> str:
    """User prompt that groups documents under the index person and each child.

    Args:
        case: The eval case to render.

    Returns:
        The prompt text, without case or family identifiers.
    """
    relatives = ", ".join(relative.person_id for relative in case.relatives)
    documents = _ordered_documents(case)
    lines = [
        f"Index person: {case.index_person}",
        f"Listed adult children: {relatives}",
        "Shared index person documents in date order:",
    ]
    for document in documents:
        if document.person_id != case.index_person:
            continue
        lines.append(
            f"[doc_id={document.doc_id} | date={document.date.isoformat()} | "
            f"kind={document.kind}]"
        )
        lines.append(document.text)
    for relative in case.relatives:
        lines.append(
            f"Child {relative.person_id} documents in date order:"
        )
        child_documents = [
            document
            for document in documents
            if document.person_id == relative.person_id
        ]
        if not child_documents:
            lines.append("(no documents)")
        for document in child_documents:
            lines.append(
                f"[doc_id={document.doc_id} | date={document.date.isoformat()} | "
                f"kind={document.kind}]"
            )
            lines.append(document.text)
    return "\n".join(lines)


def fallback_predictions(case: EvalCase) -> tuple[Prediction, ...]:
    """One honest catch-all row per child when the model call cannot be used."""
    return tuple(
        Prediction(
            case_id=case.case_id,
            person_id=relative.person_id,
            route=NO_ROUTE_FALLBACK,
            evidence=[],
        )
        for relative in case.relatives
    )


def parse_route_reply(case: EvalCase, content: str) -> tuple[Prediction, ...]:
    """Turn one reply into one prediction per listed child, or raise."""
    try:
        reply = RouteReply.model_validate(json.loads(content))
    except (ValueError, ValidationError) as error:
        raise ModelReplyError(f"reply did not match the route schema: {error}") from error

    expected = [relative.person_id for relative in case.relatives]
    rows = list(reply.routes)
    seen = [row.person_id for row in rows]
    if len(seen) != len(set(seen)):
        raise ModelReplyError("reply repeats a person")
    if set(seen) != set(expected):
        missing = sorted(set(expected) - set(seen))
        extra = sorted(set(seen) - set(expected))
        raise ModelReplyError(
            f"reply people do not match the roster; missing={missing} extra={extra}"
        )

    by_person = {row.person_id: row for row in rows}
    predictions: list[Prediction] = []
    for person_id in expected:
        row = by_person[person_id]
        evidence = list(dict.fromkeys(row.evidence))
        try:
            in_scope_citations(case, person_id, evidence)
        except ValueError as error:
            raise ModelReplyError(str(error)) from error
        predictions.append(
            Prediction(
                case_id=case.case_id,
                person_id=person_id,
                route=row.route,
                evidence=evidence,
            )
        )
    return tuple(predictions)


def _token_count(usage: object, key: str) -> int | None:
    """Read one integer token count from a response `usage` object.

    Args:
        usage: The parsed `usage` field from a model response.
        key: Token field name, such as `prompt_tokens`.

    Returns:
        The count, or None when absent or not an integer.
    """
    if not isinstance(usage, dict):
        return None
    value = usage.get(key)
    return value if isinstance(value, int) else None


class FireworksRouteModel:
    """One chat completion per case, constrained to `ROUTE_SCHEMA`."""

    name = "fireworks_single_call"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        client: httpx.Client | None = None,
        timeout: float = 60.0,
        reasoning_effort: str | None = None,
        prompt_variant: str = DEFAULT_PROMPT_VARIANT,
    ) -> None:
        system_prompt(prompt_variant)
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.prompt_variant = prompt_variant
        self._api_key = api_key
        self._client = client or httpx.Client(timeout=timeout)

    def route(self, case: EvalCase) -> ModelCallResult:
        """Call the model for one case and parse its route rows.

        Args:
            case: The eval case to route.

        Returns:
            The call result; a failed call carries fallback predictions and an
            error string.
        """
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt(self.prompt_variant)},
                {"role": "user", "content": user_prompt(case, self.prompt_variant)},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "kinrecall_case_routes",
                    "schema": ROUTE_SCHEMA,
                },
            },
            "temperature": 0,
        }
        if self.reasoning_effort is not None:
            body["reasoning_effort"] = self.reasoning_effort
        start = time.perf_counter_ns()
        try:
            response = self._client.post(
                ENDPOINT,
                json=body,
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as error:
            return ModelCallResult(
                predictions=fallback_predictions(case),
                error=f"{type(error).__name__}: {error}",
                latency_ms=(time.perf_counter_ns() - start) / 1_000_000,
                prompt_tokens=None,
                completion_tokens=None,
                total_tokens=None,
            )

        latency_ms = (time.perf_counter_ns() - start) / 1_000_000
        usage = payload.get("usage") if isinstance(payload, dict) else None
        prompt_tokens = _token_count(usage, "prompt_tokens")
        completion_tokens = _token_count(usage, "completion_tokens")
        total_tokens = _token_count(usage, "total_tokens")
        if total_tokens is None and prompt_tokens is not None and completion_tokens is not None:
            total_tokens = prompt_tokens + completion_tokens

        content: str | None = None
        try:
            content = payload["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise ModelReplyError("reply content is not a string")
            predictions = parse_route_reply(case, content)
            error_message = None
        except (KeyError, IndexError, TypeError, ModelReplyError) as error:
            predictions = fallback_predictions(case)
            error_message = f"{type(error).__name__}: {error}"

        return ModelCallResult(
            predictions=predictions,
            error=error_message,
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            raw_content=content,
        )
