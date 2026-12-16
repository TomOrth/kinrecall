"""The eval adapter reads the archive's wording from the text alone.

Each test feeds one document's text and reads the draft. Nothing here knows a
case ID, a family or an expected route, so the adapter cannot use the key.
"""

import re
from datetime import date
from pathlib import Path

import pytest

from app.eval.extraction import EvalExtractor
from app.extraction import ExtractionInput


def draft(
    text: str, *, record_kind: str = "report", document_type: str = "clinic_note"
):
    """Extract a draft from one text with the deterministic eval extractor."""
    source = ExtractionInput(
        record_id="D1",
        record_kind=record_kind,
        document_type=document_type,
        document_date=date(2020, 9, 18),
        text=text,
    )
    return EvalExtractor().extract(source)


def report(text: str):
    """Extract a draft from a lab report text."""
    return draft(text, record_kind="report", document_type="lab_report")


def amendment(text: str):
    """Extract a draft from an amendment text."""
    return draft(text, record_kind="amendment", document_type="amendment")


def test_a_report_states_its_finding_classification_and_single_finding():
    result = report(
        "HCM. Single familial finding MYBPC3 MOCK-3105 classified as likely pathogenic."
    )

    assert result.variant_key == "MOCK-3105"
    assert result.classification == "likely pathogenic"
    assert result.additional_findings_status == "none_documented"


def test_a_historical_cdna_key_stays_whole():
    """K210 borrows MYBPC3 c.1112C>G. The period in the key is not a boundary."""
    result = report(
        "HCM. Single familial finding MYBPC3 c.1112C>G classified as likely pathogenic."
    )

    assert result.variant_key == "c.1112C>G"


def test_an_amendment_reads_from_and_to():
    result = amendment(
        "We revise report D55919. The classification of MYBPC3 MOCK-3105 has changed "
        "from likely pathogenic to uncertain significance."
    )

    assert result.names_report_id == "D55919"
    assert result.variant_key == "MOCK-3105"
    assert result.previous_classification == "likely pathogenic"
    assert result.revised_classification == "variant of uncertain significance"


def test_an_amendment_reads_the_new_value_before_previously():
    result = amendment(
        "Amendment to another report D00001. MYBPC3 MOCK-8888 is now of uncertain "
        "significance, previously likely pathogenic."
    )

    assert result.names_report_id == "D00001"
    assert result.previous_classification == "likely pathogenic"
    assert result.revised_classification == "variant of uncertain significance"


def test_an_amendment_reads_former_and_revised_to():
    result = amendment(
        "Update to D74929. For MYBPC3 MOCK-3109 the former likely pathogenic "
        "interpretation has been revised to pathogenic."
    )

    assert result.previous_classification == "likely pathogenic"
    assert result.revised_classification == "pathogenic"


def test_an_amendment_that_says_remains_states_no_revision():
    result = amendment(
        "Reissue of report D42639. The classification of MYBPC3 MOCK-3101 remains "
        "likely pathogenic. Address correction only."
    )

    assert result.previous_classification == "likely pathogenic"
    assert result.revised_classification == "likely pathogenic"


def test_an_amendment_that_only_foresees_a_change_states_no_revision():
    result = amendment(
        "Report D55241 remains unchanged. A future downgrade of MYBPC3 MOCK-3111 to "
        "uncertain significance is possible."
    )

    assert result.names_report_id == "D55241"
    assert result.previous_classification is None
    assert result.revised_classification is None


def test_an_amendment_that_reports_a_disagreement_states_no_revision():
    """Another center's reading is not this laboratory's revision."""
    result = amendment(
        "Regarding D83647, another center considers MYBPC3 MOCK-3106 uncertain. "
        "Our classification remains likely pathogenic."
    )

    assert result.previous_classification == "likely pathogenic"
    assert result.revised_classification == "likely pathogenic"


def test_a_deictic_discharge_reason_spans_the_sentence_it_points_at():
    result = draft(
        "The family finding MYBPC3 MOCK-3102 was not found. On that basis routine "
        "HCM checks were discontinued."
    )

    assert result.test_result == "negative"
    assert result.plan == "On that basis routine HCM checks were discontinued."
    assert result.stated_reason == (
        "The family finding MYBPC3 MOCK-3102 was not found. On that basis routine "
        "HCM checks were discontinued."
    )


def test_a_conditional_plan_is_not_a_result():
    text = "If negative for MYBPC3 MOCK-3105, consider discharge from HCM screening."

    result = draft(text)

    assert result.plan == text
    assert result.test_result is None, "a condition is not a test that happened"
    assert result.stated_reason is None


def test_a_siblings_result_is_not_this_patients_result():
    result = draft(
        "Sibling negative for MYBPC3 MOCK-3107 and discharged from HCM screening. "
        "Our patient has no test on file."
    )

    assert result.test_result == "not_tested"
    assert result.stated_reason is None


def test_a_withdrawal_is_read_as_uncertainty():
    text = (
        "Lab withdrew the negative result for specimen misidentification. "
        "Recollection pending."
    )

    result = draft(text)

    assert result.uncertainty == text


@pytest.mark.parametrize(
    "text, record_kind, document_type",
    [
        (
            "HCM. Single familial finding MYBPC3 MOCK-3105 classified as likely "
            "pathogenic.",
            "report",
            "lab_report",
        ),
        (
            "We revise report D55919. The classification of MYBPC3 MOCK-3105 has "
            "changed from likely pathogenic to uncertain significance.",
            "amendment",
            "amendment",
        ),
        (
            "Negative for MYBPC3 MOCK-3102, therefore released from HCM screening.",
            "report",
            "clinic_note",
        ),
    ],
)
def test_every_quote_is_verbatim(text, record_kind, document_type):
    result = draft(text, record_kind=record_kind, document_type=document_type)

    assert result.quotes
    for quote in result.quotes:
        assert quote in text, f"not in the source: {quote!r}"


def test_the_same_text_reads_the_same_under_another_record_id():
    """Identity comes from the stored row, so the adapter cannot key on it."""
    text = "No MYBPC3 MOCK-3103 found. HCM follow-up was discontinued in view of that result."
    first = EvalExtractor().extract(
        ExtractionInput(
            record_id="D1",
            record_kind="report",
            document_type="clinic_note",
            document_date=date(2020, 9, 18),
            text=text,
        )
    )
    second = EvalExtractor().extract(
        ExtractionInput(
            record_id="K999-D999",
            record_kind="report",
            document_type="clinic_note",
            document_date=date(2024, 1, 1),
            text=text,
        )
    )

    assert first.model_dump() == second.model_dump()


def test_the_adapter_names_no_case():
    """A case ID in this module would let a prediction use the key."""
    source = (
        Path(__file__).resolve().parents[1] / "app" / "eval" / "extraction.py"
    ).read_text(encoding="utf-8")

    assert re.search(r"\bK\d{3}\b", source) is None
