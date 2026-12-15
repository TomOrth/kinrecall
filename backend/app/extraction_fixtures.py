"""Recorded extraction drafts for offline demos and regression tests.

These drafts stand in for a model reply so tests, demos and the app work with
no credentials. They are inputs to the pipeline, not answers: every quote is
still checked against the stored text, and every claim is still routed by the
deterministic engine. The expected results live in the tests.
"""

import hashlib
from collections.abc import Mapping

from app.extraction import (
    ExtractionDraft,
    ExtractionInput,
    FindingDraft,
    UnsupportedFixtureError,
)
from app.seed_data import DEMO_SEED

FixtureKey = tuple[str, str]

_SEED_TEXTS = {
    **{
        report.document_id: report.original_text
        for report in DEMO_SEED.reports
    },
    **{
        amendment.amendment_id: amendment.original_text
        for amendment in DEMO_SEED.amendments
    },
}

V18_AMENDMENT = _SEED_TEXTS["A1"].replace("V17", "V18")
FORMAT_ONLY_AMENDMENT = (
    "Amendment to R1. For family F17, MYBPC3 finding V17 is classified as likely "
    "pathogenic. This corrects the date format of the report issued 2019-03-05. "
    "No change to the classification."
)
TWO_FINDING_R1 = (
    "HCM panel. Our finding V17 in MYBPC3 is classified as likely pathogenic. "
    "A second finding V22 in MYH7 is also classified as likely pathogenic."
)
BENIGN_SECOND_R1 = (
    "HCM panel. Our finding V17 in MYBPC3 is classified as likely pathogenic. "
    "A second finding V31 in MYH7 is classified as benign."
)
DECLINED_R2 = "Targeted familial analysis for V17 was declined by the patient."
ORTHOPEDIC_R3 = (
    "As she did not inherit familial finding V17, we have discharged her "
    "from orthopedics."
)


def fixture_key(record_id: str, text: str) -> FixtureKey:
    """Identify one recorded document version by record ID and content."""
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return record_id, digest


FIXTURE_DRAFTS: dict[FixtureKey, ExtractionDraft] = {
    fixture_key("R1", _SEED_TEXTS["R1"]): ExtractionDraft(
        variant_key="V17",
        classification="likely pathogenic",
        additional_findings_status="none_documented",
        quotes=[
            "Our finding V17 in MYBPC3 is classified as likely pathogenic.",
            "No second pathogenic or likely pathogenic finding was reported.",
        ],
    ),
    fixture_key("R1", TWO_FINDING_R1): ExtractionDraft(
        variant_key="V17",
        classification="likely pathogenic",
        additional_findings=[
            FindingDraft(
                variant_key="V22",
                classification="likely pathogenic",
                quotes=[
                    (
                        "A second finding V22 in MYH7 is also classified as "
                        "likely pathogenic."
                    )
                ],
            )
        ],
        quotes=[
            "Our finding V17 in MYBPC3 is classified as likely pathogenic.",
            "A second finding V22 in MYH7 is also classified as likely pathogenic.",
        ],
    ),
    fixture_key("R1", BENIGN_SECOND_R1): ExtractionDraft(
        variant_key="V17",
        classification="likely pathogenic",
        additional_findings=[
            FindingDraft(
                variant_key="V31",
                classification="benign",
                quotes=["A second finding V31 in MYH7 is classified as benign."],
            )
        ],
        quotes=[
            "Our finding V17 in MYBPC3 is classified as likely pathogenic.",
            "A second finding V31 in MYH7 is classified as benign.",
        ],
    ),
    fixture_key("R2", _SEED_TEXTS["R2"]): ExtractionDraft(
        variant_key="V17",
        test_result="negative",
        quotes=["Targeted familial analysis for V17 was negative."],
    ),
    fixture_key("R2", DECLINED_R2): ExtractionDraft(
        variant_key="V17",
        test_result="not_tested",
        quotes=[DECLINED_R2],
    ),
    fixture_key("R3", _SEED_TEXTS["R3"]): ExtractionDraft(
        variant_key="V17",
        plan="discharged her from routine HCM surveillance",
        stated_reason="she did not inherit familial finding V17",
        quotes=[
            "As she did not inherit familial finding V17, we have discharged her "
            "from routine HCM surveillance."
        ],
    ),
    fixture_key("R3", ORTHOPEDIC_R3): ExtractionDraft(
        variant_key="V17",
        plan="discharged her from orthopedics",
        stated_reason="she did not inherit familial finding V17",
        quotes=[ORTHOPEDIC_R3],
    ),
    fixture_key("R4", _SEED_TEXTS["R4"]): ExtractionDraft(
        variant_key="V17",
        plan="Routine family screening ended",
        stated_reason="Familial V17 was absent",
        quotes=["Familial V17 was absent. Routine family screening ended on this basis."],
    ),
    fixture_key("R5", _SEED_TEXTS["R5"]): ExtractionDraft(
        plan="resumed regular HCM surveillance with our inherited heart service",
        quotes=[
            "He has since resumed regular HCM surveillance with our inherited "
            "heart service."
        ],
    ),
    fixture_key("R6", _SEED_TEXTS["R6"]): ExtractionDraft(
        plan="We have requested the original report.",
        uncertainty="Family recalls a normal test elsewhere.",
        quotes=[
            "Family recalls a normal test elsewhere. We have requested the "
            "original report."
        ],
    ),
    fixture_key("R71-1", _SEED_TEXTS["R71-1"]): ExtractionDraft(
        variant_key="V71",
        plan="Routine family screening ended",
        stated_reason="Familial V71 was absent",
        quotes=["Familial V71 was absent. Routine family screening ended on this basis."],
    ),
    fixture_key("A1", _SEED_TEXTS["A1"]): ExtractionDraft(
        variant_key="V17",
        names_report_id="R1",
        previous_classification="likely pathogenic",
        revised_classification="variant of uncertain significance",
        quotes=[
            "Amendment to R1. For family F17, MYBPC3 finding V17 is revised "
            "from likely pathogenic to a variant of uncertain significance."
        ],
    ),
    fixture_key("A1", V18_AMENDMENT): ExtractionDraft(
        variant_key="V18",
        names_report_id="R1",
        previous_classification="likely pathogenic",
        revised_classification="variant of uncertain significance",
        quotes=[
            "Amendment to R1. For family F17, MYBPC3 finding V18 is revised "
            "from likely pathogenic to a variant of uncertain significance."
        ],
    ),
    fixture_key("A1", FORMAT_ONLY_AMENDMENT): ExtractionDraft(
        variant_key="V17",
        names_report_id="R1",
        previous_classification="likely pathogenic",
        revised_classification="likely pathogenic",
        quotes=[FORMAT_ONLY_AMENDMENT],
    ),
}


class FixtureExtractor:
    """Return the recorded draft for one record ID and exact document text.

    It records every request, the way `RecordingModel` does, so a test can
    prove which text reached the adapter and which text never did.
    """

    name = "offline_fixture"

    def __init__(
        self, drafts: Mapping[FixtureKey, ExtractionDraft] | None = None
    ) -> None:
        self.drafts = dict(FIXTURE_DRAFTS if drafts is None else drafts)
        self.requests: list[ExtractionInput] = []

    def extract(self, source: ExtractionInput) -> ExtractionDraft:
        self.requests.append(source)
        key = fixture_key(source.record_id, source.text)
        if key not in self.drafts:
            raise UnsupportedFixtureError(
                f"no recorded draft for {source.record_id} with content hash {key[1]}"
            )
        return self.drafts[key]
