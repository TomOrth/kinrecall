from datetime import date

import pytest
from pydantic import ValidationError

from app.domain import ClinicalEvent, EvidenceRef


def test_event_with_claim_requires_evidence():
    with pytest.raises(ValidationError):
        ClinicalEvent(
            document_id="R2",
            family_id="F17",
            person_id="F17-P2",
            document_type="test_result",
            event_date=date(2020, 7, 13),
            variant_key="V17",
            test_result="negative",
        )


def test_event_keeps_claim_with_evidence():
    event = ClinicalEvent(
        document_id="R2",
        family_id="F17",
        person_id="F17-P2",
        document_type="test_result",
        event_date=date(2020, 7, 13),
        variant_key="V17",
        test_result="negative",
        evidence=[
            EvidenceRef(
                document_id="R2",
                quote="Targeted familial analysis for V17 was negative.",
                locator="paragraph 1",
            )
        ],
    )

    assert event.variant_key == "V17"
    assert event.evidence[0].document_id == "R2"
