"""Synthetic demo fixtures for families F17 and F71.

Every identifier and every text below is invented for the demo. F17 is the
case family. F71 is a separate isolation roster with a letter that copies
F17 wording, plus a unique marker used to prove F71 never leaks into an F17
view.
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.core.domain import DocumentType

#: Unique string that appears only in F71 content.
F71_LEAKAGE_MARKER = "F71-LEAK-CHECK-4KQ9"

#: The one laboratory the demo supports, as an opaque mock lab key. R1 and the
#: amendment that revises it were both issued by this laboratory.
DEMO_LABORATORY = "LAB-HCM-01"

#: A second opaque lab key. No seeded record carries it; the tests use it to
#: prove an amendment from another laboratory does not match R1.
OTHER_LABORATORY = "LAB-HCM-02"

#: The laboratory that issued the F71 isolation roster's records. Distinct from
#: every F17 value, so a leak of lab metadata is visible.
F71_LABORATORY = "LAB-HCM-71"


class FamilySeed(BaseModel):
    """One seeded family row."""

    family_id: str


class PersonSeed(BaseModel):
    """One seeded person on a family roster."""

    person_id: str
    family_id: str
    display_name: str


class RosterLinkSeed(BaseModel):
    """An explicit edge. Kinship comes from here, never from a name."""

    person_id: str
    relative_person_id: str
    relationship: Literal["child_of"]


class ReportSeed(BaseModel):
    """One seeded report with its verbatim text and ingestion metadata."""

    document_id: str
    family_id: str
    person_id: str
    document_type: DocumentType
    document_date: date
    original_text: str
    source_location: str
    #: Ingestion metadata, never the document text. None means the record
    #: carries no laboratory identity.
    laboratory_id: str | None = None


class AmendmentSeed(BaseModel):
    """One seeded amendment with its verbatim text and ingestion metadata."""

    amendment_id: str
    family_id: str
    names_report_id: str | None = None
    status: Literal["staged"] = "staged"
    document_date: date
    original_text: str
    source_location: str
    #: Ingestion metadata for the laboratory that issued the amendment.
    laboratory_id: str | None = None


class DemoSeed(BaseModel):
    """The complete demo fixture set written by `seed_database`."""

    families: list[FamilySeed]
    people: list[PersonSeed]
    roster_links: list[RosterLinkSeed]
    reports: list[ReportSeed]
    amendments: list[AmendmentSeed]


DEMO_SEED = DemoSeed(
    families=[FamilySeed(family_id="F17"), FamilySeed(family_id="F71")],
    people=[
        PersonSeed(person_id="F17-P1", family_id="F17", display_name="Parent"),
        PersonSeed(person_id="F17-P2", family_id="F17", display_name="Maya"),
        PersonSeed(person_id="F17-P3", family_id="F17", display_name="Eli"),
        PersonSeed(person_id="F17-P4", family_id="F17", display_name="Jo"),
        PersonSeed(person_id="F71-P1", family_id="F71", display_name="Isolation relative"),
    ],
    roster_links=[
        RosterLinkSeed(
            person_id="F17-P2", relative_person_id="F17-P1", relationship="child_of"
        ),
        RosterLinkSeed(
            person_id="F17-P3", relative_person_id="F17-P1", relationship="child_of"
        ),
        RosterLinkSeed(
            person_id="F17-P4", relative_person_id="F17-P1", relationship="child_of"
        ),
    ],
    reports=[
        ReportSeed(
            document_id="R1",
            family_id="F17",
            person_id="F17-P1",
            document_type="lab_report",
            document_date=date(2019, 3, 5),
            original_text=(
                "HCM panel. Our finding V17 in MYBPC3 is classified as likely "
                "pathogenic. No second pathogenic or likely pathogenic finding "
                "was reported."
            ),
            source_location="seed/f17#R1",
            laboratory_id=DEMO_LABORATORY,
        ),
        ReportSeed(
            document_id="R2",
            family_id="F17",
            person_id="F17-P2",
            document_type="test_result",
            document_date=date(2020, 7, 13),
            original_text="Targeted familial analysis for V17 was negative.",
            source_location="seed/f17#R2",
            laboratory_id=DEMO_LABORATORY,
        ),
        ReportSeed(
            document_id="R3",
            family_id="F17",
            person_id="F17-P2",
            document_type="discharge_letter",
            document_date=date(2020, 8, 4),
            original_text=(
                "As she did not inherit familial finding V17, we have discharged "
                "her from routine HCM surveillance."
            ),
            source_location="seed/f17#R3",
        ),
        ReportSeed(
            document_id="R4",
            family_id="F17",
            person_id="F17-P3",
            document_type="discharge_letter",
            document_date=date(2021, 2, 18),
            original_text=(
                "Familial V17 was absent. Routine family screening ended on this "
                "basis."
            ),
            source_location="seed/f17#R4",
        ),
        ReportSeed(
            document_id="R5",
            family_id="F17",
            person_id="F17-P3",
            document_type="clinic_note",
            document_date=date(2025, 4, 9),
            original_text=(
                "He has since resumed regular HCM surveillance with our inherited "
                "heart service."
            ),
            source_location="seed/f17#R5",
        ),
        ReportSeed(
            document_id="R6",
            family_id="F17",
            person_id="F17-P4",
            document_type="letter",
            document_date=date(2021, 12, 1),
            original_text=(
                "Family recalls a normal test elsewhere. We have requested the "
                "original report."
            ),
            source_location="seed/f17#R6",
        ),
        ReportSeed(
            document_id="R71-1",
            family_id="F71",
            person_id="F71-P1",
            document_type="discharge_letter",
            document_date=date(2021, 6, 2),
            original_text=(
                "Familial V71 was absent. Routine family screening ended on this "
                f"basis. Isolation check {F71_LEAKAGE_MARKER}."
            ),
            source_location="seed/f71#R71-1",
            laboratory_id=F71_LABORATORY,
        ),
    ],
    amendments=[
        AmendmentSeed(
            amendment_id="A1",
            family_id="F17",
            names_report_id="R1",
            document_date=date(2026, 12, 14),
            original_text=(
                "Amendment to R1. For family F17, MYBPC3 finding V17 is revised "
                "from likely pathogenic to a variant of uncertain significance. "
                "This replaces the classification issued 2019-03-05."
            ),
            source_location="seed/f17#A1",
            laboratory_id=DEMO_LABORATORY,
        )
    ],
)
