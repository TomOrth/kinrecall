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
from app.storage.seed_data import DEMO_SEED

FixtureKey = tuple[str, str]

_SEED_TEXTS = {
    **{report.document_id: report.original_text for report in DEMO_SEED.reports},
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
#: A result for a different finding, filed under the relative who was tested
#: for V17. The only stored result is then not the targeted one.
V18_RESULT_R2 = "Targeted familial analysis for V18 was negative."
ORTHOPEDIC_R3 = (
    "As she did not inherit familial finding V17, we have discharged her "
    "from orthopedics."
)
#: A discharge that names routine HCM surveillance but states no reason, so
#: the reliance on the amended finding is not documented.
UNEXPLAINED_DISCHARGE_R3 = (
    "We have discharged her from routine HCM surveillance. No reason documented."
)
#: A plan the clinic considered and never carried out.
HYPOTHETICAL_DISCHARGE_R3 = (
    "If the familial finding V17 had been absent, we would have discharged her "
    "from routine HCM surveillance."
)
#: A normal scan with a discharge plan, and no genetic result at all.
NORMAL_SCAN_R3 = (
    "Echocardiogram was normal. We have discharged her from routine HCM surveillance."
)
#: A clinic note withdrawing an earlier result.
WITHDRAWN_RESULT_NOTE = (
    "The V17 result reported in R2 was issued in error and is withdrawn."
)
#: A letter that muses about a revision without making one. It states no prior
#: or revised classification, so the gate has no completed revision to match.
HYPOTHETICAL_AMENDMENT = (
    "If familial finding V17 were reclassified as a variant of uncertain "
    "significance, relatives discharged on that basis would need renewed "
    "screening. This letter is a planning note and makes no change to report R1."
)
#: A public database entry. It reports what a database lists, and says the
#: laboratory's own report stands as issued, so it revises nothing.
DATABASE_UPDATE_AMENDMENT = (
    "Public database update dated 2026-12-10. MYBPC3 finding V17 is now listed "
    "as a variant of uncertain significance. This entry does not revise our "
    "report R1, which stands as issued 2019-03-05."
)
#: A real revision whose stated prior classification is not the one R1 states.
PRIOR_CLASSIFICATION_AMENDMENT = (
    "Amendment to R1. For family F17, MYBPC3 finding V17 is revised from "
    "pathogenic to a variant of uncertain significance. This replaces the "
    "classification issued 2019-03-05."
)
#: A revision whose letter names a different report than the stored row does.
#: The row names R1 and the letter names R99, so extraction reports the
#: conflict instead of writing one over the other.
CONFLICTING_REPORT_AMENDMENT = _SEED_TEXTS["A1"].replace(
    "Amendment to R1", "Amendment to R99"
)
#: A revision whose stored row names R1 and whose letter never states which
#: report it revises. The reference rests on metadata alone, so no quote can
#: prove the match.
UNREFERENCED_REPORT_AMENDMENT = (
    "For family F17, MYBPC3 finding V17 is revised from likely pathogenic to a "
    "variant of uncertain significance. This replaces the classification issued "
    "2019-03-05."
)
#: A revision whose stored row names R1 and whose letter never states which
#: report it revises. The adapter reports no report reference at all, so
#: extraction raises `missing_field` for names_report_id.
MISSING_REPORT_REFERENCE_AMENDMENT = (
    "MYBPC3 finding V17 is revised from likely pathogenic to a variant of "
    "uncertain significance for family F17, replacing the classification issued "
    "2019-03-05."
)
#: A clinic note stating that HCM surveillance resumed. The seeded R5 carries
#: this wording; `fixture_key("R8", RESUMED_SURVEILLANCE_NOTE)` lets a test
#: file the same note under another record ID.
RESUMED_SURVEILLANCE_NOTE = _SEED_TEXTS["R5"]
#: R1 without the sentence about further findings, so the report is silent.
SILENT_R1 = "HCM panel. Our finding V17 in MYBPC3 is classified as likely pathogenic."
#: R1 whose copy leaves the question of a second finding open.
AMBIGUOUS_R1 = (
    f"{SILENT_R1} Whether a second finding was reported is unclear from this copy."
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
    fixture_key("R2", V18_RESULT_R2): ExtractionDraft(
        variant_key="V18",
        test_result="negative",
        quotes=[V18_RESULT_R2],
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
    fixture_key("R3", UNEXPLAINED_DISCHARGE_R3): ExtractionDraft(
        plan="We have discharged her from routine HCM surveillance",
        quotes=[UNEXPLAINED_DISCHARGE_R3],
    ),
    fixture_key("R3", ORTHOPEDIC_R3): ExtractionDraft(
        variant_key="V17",
        plan="discharged her from orthopedics",
        stated_reason="she did not inherit familial finding V17",
        quotes=[ORTHOPEDIC_R3],
    ),
    fixture_key("R3", HYPOTHETICAL_DISCHARGE_R3): ExtractionDraft(
        variant_key="V17",
        plan="we would have discharged her from routine HCM surveillance",
        stated_reason="If the familial finding V17 had been absent",
        quotes=[HYPOTHETICAL_DISCHARGE_R3],
    ),
    fixture_key("R3", NORMAL_SCAN_R3): ExtractionDraft(
        plan="We have discharged her from routine HCM surveillance",
        quotes=[NORMAL_SCAN_R3],
    ),
    fixture_key("R7", WITHDRAWN_RESULT_NOTE): ExtractionDraft(
        variant_key="V17",
        plan=WITHDRAWN_RESULT_NOTE,
        quotes=[WITHDRAWN_RESULT_NOTE],
    ),
    fixture_key("R4", _SEED_TEXTS["R4"]): ExtractionDraft(
        variant_key="V17",
        plan="Routine family screening ended",
        stated_reason="Familial V17 was absent",
        quotes=[
            "Familial V17 was absent. Routine family screening ended on this basis."
        ],
    ),
    fixture_key("R5", _SEED_TEXTS["R5"]): ExtractionDraft(
        plan="resumed regular HCM surveillance with our inherited heart service",
        quotes=[
            "He has since resumed regular HCM surveillance with our inherited "
            "heart service."
        ],
    ),
    fixture_key("R8", RESUMED_SURVEILLANCE_NOTE): ExtractionDraft(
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
        quotes=[
            "Familial V71 was absent. Routine family screening ended on this basis."
        ],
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
    fixture_key("A1", HYPOTHETICAL_AMENDMENT): ExtractionDraft(
        variant_key="V17",
        names_report_id="R1",
        quotes=[HYPOTHETICAL_AMENDMENT],
    ),
    fixture_key("A1", DATABASE_UPDATE_AMENDMENT): ExtractionDraft(
        variant_key="V17",
        names_report_id="R1",
        quotes=[DATABASE_UPDATE_AMENDMENT],
    ),
    fixture_key("A1", PRIOR_CLASSIFICATION_AMENDMENT): ExtractionDraft(
        variant_key="V17",
        names_report_id="R1",
        previous_classification="pathogenic",
        revised_classification="variant of uncertain significance",
        quotes=[
            "Amendment to R1.",
            "MYBPC3 finding V17 is revised from pathogenic to a variant of "
            "uncertain significance.",
        ],
    ),
    fixture_key("A1", CONFLICTING_REPORT_AMENDMENT): ExtractionDraft(
        variant_key="V17",
        names_report_id="R99",
        previous_classification="likely pathogenic",
        revised_classification="variant of uncertain significance",
        quotes=[
            "Amendment to R99. For family F17, MYBPC3 finding V17 is revised "
            "from likely pathogenic to a variant of uncertain significance."
        ],
    ),
    fixture_key("A1", UNREFERENCED_REPORT_AMENDMENT): ExtractionDraft(
        variant_key="V17",
        names_report_id="R1",
        previous_classification="likely pathogenic",
        revised_classification="variant of uncertain significance",
        quotes=[
            "For family F17, MYBPC3 finding V17 is revised from likely "
            "pathogenic to a variant of uncertain significance."
        ],
    ),
    fixture_key("A1", MISSING_REPORT_REFERENCE_AMENDMENT): ExtractionDraft(
        variant_key="V17",
        previous_classification="likely pathogenic",
        revised_classification="variant of uncertain significance",
        quotes=[MISSING_REPORT_REFERENCE_AMENDMENT],
    ),
    fixture_key("R1", SILENT_R1): ExtractionDraft(
        variant_key="V17",
        classification="likely pathogenic",
        quotes=[SILENT_R1],
    ),
    fixture_key("R1", AMBIGUOUS_R1): ExtractionDraft(
        variant_key="V17",
        classification="likely pathogenic",
        additional_findings_status="ambiguous",
        quotes=[AMBIGUOUS_R1],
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
        """Record the request and return the matching fixture draft.

        Args:
            source: The record text and metadata to look up.

        Returns:
            The recorded draft for this record ID and content.

        Raises:
            UnsupportedFixtureError: No recorded draft matches.
        """
        self.requests.append(source)
        key = fixture_key(source.record_id, source.text)
        if key not in self.drafts:
            raise UnsupportedFixtureError(
                f"no recorded draft for {source.record_id} matches this text "
                f"(content {key[1][:8]})"
            )
        return self.drafts[key]

    def close(self) -> None:
        """The fixture adapter holds no resource."""
