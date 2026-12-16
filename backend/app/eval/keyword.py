"""Keyword baseline for the eval comparison: variant plus "negative".

This is the simple search the brief asks to compare against the full workflow.
For each listed child it reads the same family-scoped documents the app
authorizes: the index person's records and that child's own records. A child is
flagged as a prior discharge when those records contain both the variant key
named in the index report and the whole word "negative".

It does not read the amendment gate, the reason for a discharge, later care,
contradictions, or any absence synonym such as "absent" or "not detected".
Those limits are the point of the comparison. The output uses the archive's
prediction shape so the supplied scorer can read it. A row with no keyword hit
uses `missing_evidence`, the archive's catch-all route, so the baseline's
binary prior-discharge result is comparable with KinRecall's.
"""

import re

from app.eval.archive import EvalCase, EvalDocument
from app.eval.benchmark import EvalRoute, Prediction
from app.eval.extraction import variant_key

#: The literal word the brief names. Whole word, case-insensitive.
NEGATIVE = re.compile(r"\bnegative\b", re.IGNORECASE)


def _index_report(case: EvalCase) -> EvalDocument:
    """The single report document the case treats as the index report.

    Args:
        case: The eval case to inspect.

    Returns:
        The first document of kind `report`.
    """
    return next(doc for doc in case.documents if doc.kind == "report")


def _variant(case: EvalCase) -> str | None:
    """The variant key the index person's report states."""
    return variant_key(_index_report(case).text)


def _authorized_documents(case: EvalCase, person_id: str) -> list[EvalDocument]:
    """The index person's records plus this child's own, as the app scopes them."""
    allowed = {case.index_person, person_id}
    return sorted(
        (doc for doc in case.documents if doc.person_id in allowed),
        key=lambda doc: (doc.date, doc.doc_id),
    )


def _mentions_variant(text: str, variant: str | None) -> bool:
    """Whether `text` mentions the variant key, case-insensitively.

    Args:
        text: Document or report text to search.
        variant: Variant key to look for, or None when the case names none.

    Returns:
        True when the variant key appears in the text.
    """
    return variant is not None and variant.casefold() in text.casefold()


def keyword_hit(
    case: EvalCase, person_id: str
) -> tuple[bool, list[str]]:
    """Whether one child's authorized records hold the variant and "negative".

    Returns the flag and the document IDs that matched either term, in date
    order, so a reviewer can open the same excerpts the baseline used.
    """
    variant = _variant(case)
    documents = _authorized_documents(case, person_id)
    has_variant = any(_mentions_variant(doc.text, variant) for doc in documents)
    has_negative = any(NEGATIVE.search(doc.text) for doc in documents)
    matched = [
        doc.doc_id
        for doc in documents
        if _mentions_variant(doc.text, variant) or NEGATIVE.search(doc.text)
    ]
    return (has_variant and has_negative), matched


def keyword_predictions(case: EvalCase) -> list[Prediction]:
    """One baseline prediction per listed child, never the index person."""
    predictions: list[Prediction] = []
    for relative in case.relatives:
        hit, matched = keyword_hit(case, relative.person_id)
        route: EvalRoute = "review_discharge" if hit else "missing_evidence"
        predictions.append(
            Prediction(
                case_id=case.case_id,
                person_id=relative.person_id,
                route=route,
                evidence=matched if hit else [],
            )
        )
    return predictions
