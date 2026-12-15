"""The offline adapter: recorded drafts for the seeded demo roster.

These drafts stand in for a model reply so tests, demos and the app work with
no credentials. They are inputs to the pipeline, not answers: every quote is
still checked against the stored text, and every claim is still routed by the
deterministic engine. The expected results live in the tests.
"""

from collections.abc import Mapping

from app.extraction import ExtractionDraft, ExtractionInput

FIXTURE_DRAFTS: dict[str, ExtractionDraft] = {
    "R1": ExtractionDraft(
        variant_key="V17",
        classification="likely pathogenic",
        quotes=[
            "Our finding V17 in MYBPC3 is classified as likely pathogenic.",
            "No second pathogenic or likely pathogenic finding was reported.",
        ],
    ),
    "R2": ExtractionDraft(
        variant_key="V17",
        test_result="negative",
        quotes=["Targeted familial analysis for V17 was negative."],
    ),
    "R3": ExtractionDraft(
        variant_key="V17",
        plan="discharged her from routine HCM surveillance",
        stated_reason="she did not inherit familial finding V17",
        quotes=[
            "As she did not inherit familial finding V17, we have discharged her "
            "from routine HCM surveillance."
        ],
    ),
    "R4": ExtractionDraft(
        variant_key="V17",
        plan="Routine family screening ended",
        stated_reason="Familial V17 was absent",
        quotes=["Familial V17 was absent. Routine family screening ended on this basis."],
    ),
    "R5": ExtractionDraft(
        plan="resumed regular HCM surveillance with our inherited heart service",
        quotes=[
            "He has since resumed regular HCM surveillance with our inherited "
            "heart service."
        ],
    ),
    "R6": ExtractionDraft(
        plan="We have requested the original report.",
        uncertainty="Family recalls a normal test elsewhere.",
        quotes=[
            "Family recalls a normal test elsewhere. We have requested the "
            "original report."
        ],
    ),
    "R71-1": ExtractionDraft(
        variant_key="V71",
        plan="Routine family screening ended",
        stated_reason="Familial V71 was absent",
        quotes=["Familial V71 was absent. Routine family screening ended on this basis."],
    ),
    "A1": ExtractionDraft(
        variant_key="V17",
        names_report_id="R1",
        previous_classification="likely pathogenic",
        revised_classification="variant of uncertain significance",
        quotes=[
            "Amendment to R1. For family F17, MYBPC3 finding V17 is revised "
            "from likely pathogenic to a variant of uncertain significance."
        ],
    ),
}


class FixtureExtractor:
    """Offline adapter that returns the recorded draft for one record ID.

    It records every request, the way `RecordingModel` does, so a test can
    prove which text reached the adapter and which text never did.
    """

    name = "offline_fixture"

    def __init__(self, drafts: Mapping[str, ExtractionDraft] | None = None) -> None:
        self.drafts = dict(FIXTURE_DRAFTS if drafts is None else drafts)
        self.requests: list[ExtractionInput] = []

    def extract(self, source: ExtractionInput) -> ExtractionDraft:
        self.requests.append(source)
        return self.drafts.get(source.record_id, ExtractionDraft())
