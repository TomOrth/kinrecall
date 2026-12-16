"""The ten amendment review regressions from issue #3 and the buildathon brief.

Each test states one expected behavior and runs offline against the seeded
F17 and F71 fixtures. Until #6 and #7 land, every test here is expected to
fail on an unmet assertion; the recorded baseline lives in
`docs/issue-03-baseline.md`.

Case numbering follows the brief's test table.
"""

from datetime import date

from app.core.access import resolve_scope
from app.core.review import assign_review, preview_amendment
from app.extraction.fixtures import (
    DECLINED_R2,
    FORMAT_ONLY_AMENDMENT,
    ORTHOPEDIC_R3,
    TWO_FINDING_R1,
    V18_AMENDMENT,
)
from app.storage.seed_data import F71_LEAKAGE_MARKER

AMENDMENT_A1 = "A1"
FAMILY_F17 = "F17"
PARENT = "F17-P1"
MAYA = "F17-P2"
ELI = "F17-P3"
JO = "F17-P4"


def reviews_for(preview, person_id):
    """The preview's review entries for one person."""
    return [review for review in preview.reviews if review.person_id == person_id]


def test_case_01_maya_gets_one_review_with_four_sources(connection):
    preview = preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )

    assert preview.gate is not None, "no amendment verdict: the gate is not implemented"
    assert preview.gate.status == "qualifies"

    maya = reviews_for(preview, MAYA)
    assert len(maya) == 1, f"expected one review for Maya, got {maya}"
    assert maya[0].route == "review_discharge"
    assert set(maya[0].citations) == {"R1", "R2", "R3", "A1"}

    assert reviews_for(preview, PARENT) == [], (
        "the parent is the source case, not a worklist entry"
    )


def test_case_02_v18_in_the_same_gene_reports_a_mismatch(connection, replace_amendment):
    replace_amendment(AMENDMENT_A1, V18_AMENDMENT)
    preview = preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )

    assert preview.gate is not None, "no amendment verdict: the gate is not implemented"
    assert preview.gate.status == "outside_trigger"
    assert preview.gate.reason == "finding_mismatch"
    assert preview.gate.amendment_finding == "V18"
    assert preview.gate.report_finding == "V17", (
        "the mismatch must be shown, not inferred"
    )
    assert preview.reviews == [], "V18 must not match the V17 discharge"


def test_case_03_replaying_a1_after_assignment_adds_no_duplicate(connection):
    preview = preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )
    maya = reviews_for(preview, MAYA)
    assert len(maya) == 1, (
        f"expected one review for Maya before any assignment, got {maya}"
    )

    task_id = assign_review(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
        person_id=MAYA,
        review_type="review_discharge",
        owner="counselor.demo",
        reviewer="counselor.demo",
    )
    replay = assign_review(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
        person_id=MAYA,
        review_type="review_discharge",
        owner="counselor.demo",
        reviewer="counselor.demo",
    )
    assert replay == task_id, (
        "one amendment, person and review type must reuse one task"
    )

    replayed_preview = preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )
    maya = reviews_for(replayed_preview, MAYA)
    assert len(maya) == 1, f"replay duplicated Maya's review: {maya}"
    assert maya[0].task_id == task_id, "the preview must show the existing assignment"


def test_case_04_eli_reconciles_the_later_plan(connection):
    preview = preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )

    eli = reviews_for(preview, ELI)
    assert len(eli) == 1, f"expected one entry for Eli, got {eli}"
    assert eli[0].route == "reconcile_active"
    assert eli[0].citations == ["R4", "R5"], (
        "Eli's discharge and his later resumed care must appear in date order"
    )
    assert "review_discharge" not in [review.route for review in eli], (
        "care already resumed, so Eli must not receive a resumption request"
    )


def test_case_05_jo_alone_requests_the_original_evidence(connection, drop_reports):
    drop_reports("R2", "R3", "R4", "R5")
    preview = preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )

    jo = reviews_for(preview, JO)
    assert len(jo) == 1, f"expected one entry for Jo, got {jo}"
    assert jo[0].route == "missing_evidence"
    assert {"R6", "A1"}.issubset(set(jo[0].citations)), (
        "Jo's recalled normal test and the amendment must both be cited"
    )
    assert "review_discharge" not in [review.route for review in jo], (
        "a recalled normal test is not a documented negative result"
    )


def test_case_06_an_unrelated_discharge_flags_the_missing_hcm_plan(
    connection, replace_report
):
    replace_report("R3", ORTHOPEDIC_R3)
    preview = preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )

    maya = reviews_for(preview, MAYA)
    assert len(maya) == 1, f"expected one entry for Maya, got {maya}"
    assert maya[0].route == "missing_evidence"
    assert "review_discharge" not in [review.route for review in maya], (
        "an orthopedic discharge is not a documented HCM discharge"
    )


def test_case_07_a_declined_test_against_a_discharge_needs_manual_review(
    connection, replace_report
):
    replace_report("R2", DECLINED_R2)
    preview = preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )

    maya = reviews_for(preview, MAYA)
    assert len(maya) == 1, f"expected one entry for Maya, got {maya}"
    assert maya[0].route == "manual_review"
    assert {"R2", "R3"}.issubset(set(maya[0].citations)), (
        "the declined test and the discharge that relied on it must both be cited"
    )
    assert "review_discharge" not in [review.route for review in maya], (
        "a discharge resting on a test that was never taken is a contradiction"
    )


def test_case_08_an_f71_lookalike_never_reaches_the_preview(connection, add_report):
    add_report(
        document_id="R71-2",
        family_id="F71",
        person_id="F71-P1",
        document_type="discharge_letter",
        document_date=date(2021, 2, 18),
        text=(
            "Familial V17 was absent. Routine family screening ended on this basis. "
            f"Isolation check {F71_LEAKAGE_MARKER}."
        ),
    )
    preview = preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )
    payload = preview.model_dump_json()

    cited = {citation for review in preview.reviews for citation in review.citations}
    assert F71_LEAKAGE_MARKER not in payload, "F71 content leaked into an F17 preview"
    assert "R71-2" not in cited, "an F71 document must not be cited from an F17 preview"
    assert not any(review.person_id.startswith("F71") for review in preview.reviews), (
        "F71 people must not appear in an F17 preview"
    )

    assert reviews_for(preview, MAYA), (
        "isolation must not break the F17 worklist: Maya is still expected"
    )


def test_case_09_a_formatting_only_correction_is_not_a_downgrade(
    connection, replace_amendment
):
    replace_amendment(AMENDMENT_A1, FORMAT_ONLY_AMENDMENT)
    preview = preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )

    assert preview.gate is not None, "no amendment verdict: the gate is not implemented"
    assert preview.gate.status == "outside_trigger"
    assert preview.gate.reason == "no_downgrade"
    assert preview.reviews == [], "a formatting correction must not open reviews"


def test_case_10_a_second_causal_finding_defers_to_a_specialist(
    connection, replace_report
):
    replace_report("R1", TWO_FINDING_R1)
    preview = preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )

    assert preview.gate is not None, "no amendment verdict: the gate is not implemented"
    assert preview.gate.status == "outside_trigger"
    assert preview.gate.reason == "multiple_causal_findings"
    assert preview.reviews == [], (
        "a multi-variant case leaves the single-variant rule and goes to a specialist"
    )
