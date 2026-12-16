"""The routes each relative gets after a qualified amendment, from issue #7.

Every test drives the public preview with the seeded F17 history and one
change to the input. The assertions read the route, the reason and the cited
documents, never the checks that produced them.

The ten cases in `tests/test_review_contract.py` come from the buildathon
brief. These cover the rest of #7's acceptance list: a hypothetical plan, a
normal scan, a withdrawn result, a result for another finding, a broken
chronology, a sibling's result, an unreadable record, and a relative whose
record claims nothing.
"""

from datetime import date

import pytest

from app.core.access import RecordNotFound, resolve_scope
from app.core.review import assign_review, preview_amendment
from app.core.route_engine import (
    RelativeChain,
    RelativeEvent,
    RouteContext,
    route_person,
)
from app.extraction.fixtures import (
    CONFLICTING_REPORT_AMENDMENT,
    DECLINED_R2,
    HYPOTHETICAL_DISCHARGE_R3,
    NORMAL_SCAN_R3,
    ORTHOPEDIC_R3,
    RESUMED_SURVEILLANCE_NOTE,
    UNEXPLAINED_DISCHARGE_R3,
    V18_RESULT_R2,
    WITHDRAWN_RESULT_NOTE,
)

AMENDMENT_A1 = "A1"
FAMILY_F17 = "F17"
PARENT = "F17-P1"
MAYA = "F17-P2"
ELI = "F17-P3"


def reviews_for(preview, person_id):
    """The preview's review entries for one person."""
    return [review for review in preview.reviews if review.person_id == person_id]


def preview(connection):
    """Preview the F17 fixture amendment through the real extractor."""
    return preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )


def test_a_hypothetical_plan_is_missing_evidence(connection, replace_report):
    """A plan the clinic considered is not a discharge it carried out."""
    replace_report("R3", HYPOTHETICAL_DISCHARGE_R3)

    maya = reviews_for(preview(connection), MAYA)

    assert len(maya) == 1
    assert maya[0].route == "missing_evidence"
    assert {"R3", "A1"}.issubset(set(maya[0].citations))


def test_a_discharge_with_no_stated_reason_keeps_the_gap_visible(
    connection, replace_report
):
    """A missing reason is shown as missing, never filled in by the app."""
    replace_report("R3", UNEXPLAINED_DISCHARGE_R3)

    maya = reviews_for(preview(connection), MAYA)

    assert len(maya) == 1
    assert maya[0].route == "missing_evidence"
    assert "no reason tied to the amended finding" in maya[0].reason
    assert "reliance is not documented" in maya[0].reason
    assert {"R3", "A1"}.issubset(set(maya[0].citations))


def test_no_route_reason_reads_as_a_diagnosis_or_clinical_advice(
    connection, replace_report
):
    """Every reason describes a record. None diagnoses or prescribes care."""
    scenarios = [
        ("R2", DECLINED_R2),
        ("R3", ORTHOPEDIC_R3),
        ("R3", UNEXPLAINED_DISCHARGE_R3),
        ("R3", HYPOTHETICAL_DISCHARGE_R3),
        ("R3", NORMAL_SCAN_R3),
    ]
    reasons = [review.reason for review in preview(connection).reviews]
    for record_id, text in scenarios:
        replace_report(record_id, text)
        reasons.extend(review.reason for review in preview(connection).reviews)

    for reason in reasons:
        lowered = reason.lower()
        for forbidden in (
            "diagnos",
            "risk score",
            "screening schedule",
            "recommend",
            "should",
        ):
            assert forbidden not in lowered, (forbidden, reason)


def test_a_normal_scan_is_missing_evidence(connection, replace_report):
    """A normal scan is not a genetic result, so no reliance is documented."""
    replace_report("R3", NORMAL_SCAN_R3)

    maya = reviews_for(preview(connection), MAYA)

    assert len(maya) == 1
    assert maya[0].route == "missing_evidence"
    assert "R3" in maya[0].citations


def test_a_withdrawn_result_needs_manual_review(connection, add_report):
    add_report(
        document_id="R7",
        family_id=FAMILY_F17,
        person_id=MAYA,
        document_type="clinic_note",
        document_date=date(2020, 9, 1),
        text=WITHDRAWN_RESULT_NOTE,
    )

    maya = reviews_for(preview(connection), MAYA)

    assert len(maya) == 1
    assert maya[0].route == "manual_review"
    assert {"R2", "R7"}.issubset(set(maya[0].citations)), (
        "the withdrawn result and the note that withdraws it must both be cited"
    )


def test_a_result_for_another_finding_needs_manual_review(connection, replace_report):
    """The only stored result is not the targeted one, so a human must read it."""
    replace_report("R2", V18_RESULT_R2)

    maya = reviews_for(preview(connection), MAYA)

    assert len(maya) == 1
    assert maya[0].route == "manual_review"
    assert {"R2", "R3"}.issubset(set(maya[0].citations))
    assert "review_discharge" not in [review.route for review in maya]


def test_a_result_dated_after_its_discharge_needs_manual_review(
    connection, redate_report
):
    redate_report("R3", date(2020, 1, 6))

    maya = reviews_for(preview(connection), MAYA)

    assert len(maya) == 1
    assert maya[0].route == "manual_review"
    assert {"R2", "R3"}.issubset(set(maya[0].citations))


def test_a_discharge_dated_after_the_amendment_is_not_a_prior_decision(
    connection, redate_report
):
    """The worklist holds earlier decisions, so a later one is not on it."""
    redate_report("R3", date(2027, 6, 1))

    assert reviews_for(preview(connection), MAYA) == []


def test_a_siblings_result_never_backs_this_relative(connection, move_report):
    """R2 is Eli's after the move, so Maya's chain cannot cite it."""
    move_report("R2", ELI)

    current = preview(connection)
    maya = reviews_for(current, MAYA)
    eli = reviews_for(current, ELI)

    assert len(maya) == 1
    assert "R2" not in maya[0].citations, "a sibling's result was attributed to Maya"
    assert eli[0].route == "reconcile_active"
    assert eli[0].citations == ["R4", "R5"]


def test_a_later_discharge_supersedes_an_earlier_resumption(connection, redate_report):
    """Historical surveillance cannot outrank a discharge that followed it."""
    redate_report("R5", date(2020, 1, 5))

    eli = reviews_for(preview(connection), ELI)

    assert len(eli) == 1
    assert eli[0].route == "review_discharge", (
        "the later discharge is what the record now says, so care does not "
        "continue on an earlier resumption"
    )
    assert {"R4", "A1"}.issubset(set(eli[0].citations))


def test_a_discharge_without_the_later_note_is_a_discharge_review(
    connection, drop_reports
):
    """Eli's own letter states the finding was absent, so it is a review."""
    drop_reports("R5")

    eli = reviews_for(preview(connection), ELI)

    assert len(eli) == 1
    assert eli[0].route == "review_discharge"
    assert eli[0].citations == ["R1", "R4", "A1"]


def test_a_record_that_cannot_be_read_needs_manual_review(connection, add_report):
    add_report(
        document_id="R9",
        family_id=FAMILY_F17,
        person_id=MAYA,
        document_type="clinic_note",
        document_date=date(2022, 1, 4),
        text="A note with no recorded extraction draft.",
    )

    maya = reviews_for(preview(connection), MAYA)

    assert len(maya) == 1
    assert maya[0].route == "manual_review"
    assert "R9" in maya[0].citations


def test_a_relative_whose_record_claims_nothing_is_not_on_the_worklist(
    connection, drop_reports
):
    """No stored claim about the finding means nothing for a counselor to read."""
    drop_reports("R2", "R3", "R4", "R5", "R6")

    assert preview(connection).reviews == []


def test_the_source_patient_is_never_routed(connection, add_report):
    """A plan on the source case's own record does not make it a relative."""
    add_report(
        document_id="R8",
        family_id=FAMILY_F17,
        person_id=PARENT,
        document_type="clinic_note",
        document_date=date(2025, 4, 9),
        text=RESUMED_SURVEILLANCE_NOTE,
    )

    current = preview(connection)

    assert reviews_for(current, PARENT) == []
    assert PARENT not in {review.person_id for review in current.reviews}


def test_the_source_patient_cannot_be_assigned_a_review(connection, add_report):
    """The assignment path enforces the same exclusion as the routing path."""
    add_report(
        document_id="R8",
        family_id=FAMILY_F17,
        person_id=PARENT,
        document_type="clinic_note",
        document_date=date(2025, 4, 9),
        text=RESUMED_SURVEILLANCE_NOTE,
    )

    with pytest.raises(RecordNotFound):
        assign_review(
            resolve_scope(connection, family_id=FAMILY_F17),
            amendment_id=AMENDMENT_A1,
            person_id=PARENT,
            review_type="reconcile_active",
            owner="counselor.demo",
            reviewer="counselor.demo",
        )
    assert connection.execute("SELECT COUNT(*) FROM review_tasks").fetchone()[0] == 0


def test_a_conflicting_report_reference_lists_no_relatives(
    connection, replace_amendment
):
    """A gate that cannot show the report match opens no worklist."""
    replace_amendment(AMENDMENT_A1, CONFLICTING_REPORT_AMENDMENT)

    current = preview(connection)

    assert current.gate is not None
    assert current.gate.reason == "conflicting_identity"
    assert current.reviews == []


def test_every_route_states_a_reason_and_cites_stored_sources(connection):
    current = preview(connection)

    assert {review.person_id for review in current.reviews} == {MAYA, ELI, "F17-P4"}
    for review in current.reviews:
        assert review.reason, f"{review.person_id} has no reason"
    cited = {citation for review in current.reviews for citation in review.citations}
    stored = {
        row["document_id"]
        for row in connection.execute("SELECT document_id FROM reports")
    } | {
        row["amendment_id"]
        for row in connection.execute("SELECT amendment_id FROM amendments")
    }
    assert cited <= stored, f"unresolvable citations: {cited - stored}"
    assert PARENT not in {review.person_id for review in current.reviews}


def test_an_assigned_review_survives_input_that_no_longer_routes_it(
    connection, replace_report
):
    """A replay never silently erases a counselor's task."""
    task_id = assign_review(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
        person_id=MAYA,
        review_type="review_discharge",
        owner="counselor.demo",
        reviewer="counselor.demo",
    )
    replace_report("R3", ORTHOPEDIC_R3)

    maya = reviews_for(preview(connection), MAYA)

    routes = {review.route: review for review in maya}
    assert routes["missing_evidence"].task_id is None
    assert routes["missing_evidence"].historical is False
    assert routes["review_discharge"].task_id == task_id
    assert routes["review_discharge"].historical is True
    assert routes["review_discharge"].citations == ["R1", "R2", "R3", "A1"]


CONTEXT = RouteContext(
    amendment_id="A1",
    amendment_date=date(2026, 12, 14),
    finding="MOCK-1",
    source_report_id="R1",
    source_person_id="P1",
)


def event(document_id: str, **overrides) -> RelativeEvent:
    """Build a minimal relative event for one document with overrides."""
    base = {
        "document_id": document_id,
        "event_date": date(2020, 9, 18),
        "plan_kind": None,
        "mentions_hcm": False,
        "relies_on_finding": False,
        "reason_points_back": False,
        "states_withdrawal": False,
        "targets_finding": False,
        "test_result": None,
    }
    base.update(overrides)
    return RelativeEvent(**base)


def test_ongoing_surveillance_without_a_prior_discharge_reconciles():
    """Eval rule 3: documented ongoing HCM surveillance is reconcile_active."""
    chain = RelativeChain(
        person_id="P2",
        events=[
            event(
                "D1",
                plan_kind="resume",
                mentions_hcm=True,
                targets_finding=True,
                test_result="negative",
            )
        ],
    )

    review = route_person(chain, CONTEXT)

    assert review is not None
    assert review.route == "reconcile_active"
    assert review.citations == ["D1"]


def test_two_conflicting_results_for_the_finding_need_manual_review():
    """Eval rule 2: incompatible results need a human, even with no discharge."""
    chain = RelativeChain(
        person_id="P2",
        events=[
            event("D1", targets_finding=True, test_result="negative"),
            event(
                "D2",
                event_date=date(2022, 9, 18),
                targets_finding=True,
                test_result="positive",
            ),
        ],
    )

    review = route_person(chain, CONTEXT)

    assert review is not None
    assert review.route == "manual_review"
    assert review.citations == ["D1", "D2"]


def test_a_withdrawal_that_names_no_variant_still_needs_manual_review():
    """A correction note in a relative's chain concerns that relative's result."""
    chain = RelativeChain(
        person_id="P2",
        events=[
            event("D1", targets_finding=True, test_result="negative"),
            event(
                "D2",
                event_date=date(2022, 9, 18),
                states_withdrawal=True,
            ),
        ],
    )

    review = route_person(chain, CONTEXT)

    assert review is not None
    assert review.route == "manual_review"
    assert review.citations == ["D1", "D2"]
