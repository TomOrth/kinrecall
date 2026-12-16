"""Stored records: documents, amendments, their text versions and evidence."""

from fastapi import APIRouter

from app.core.access import Amendment, AmendmentMeta, Document, TextVersion
from app.core.records import RecordVersion, recorded_versions, replace_text
from app.deps import ExtractorDep, ScopeDep, VersionId
from app.extraction import RecordEvidence, record_evidence
from app.schemas import TextRequest

router = APIRouter(prefix="/api/families/{family_id}", tags=["records"])


@router.get("/people/{person_id}/documents", response_model=list[Document])
def person_documents(person_id: str, scope: ScopeDep) -> list[Document]:
    """The source view for one relative: authorized person, then text."""
    return [
        scope.read_document(meta.document_id) for meta in scope.document_meta(person_id)
    ]


@router.get("/documents/{record_id}", response_model=Document)
def read_document(record_id: str, scope: ScopeDep) -> Document:
    """One stored document with its verbatim text."""
    return scope.read_document(record_id)


@router.get("/amendments", response_model=list[AmendmentMeta])
def list_amendments(scope: ScopeDep) -> list[AmendmentMeta]:
    """Every amendment in this family, without loading any text."""
    return scope.amendment_meta()


@router.get("/amendments/{record_id}", response_model=Amendment)
def read_amendment(record_id: str, scope: ScopeDep) -> Amendment:
    """One amendment with its verbatim text, for the pane that shows it."""
    return scope.read_amendment(record_id)


@router.get("/records/{record_id}/evidence", response_model=RecordEvidence)
def record_source(
    record_id: str,
    scope: ScopeDep,
    extractor: ExtractorDep,
    version_id: VersionId = None,
) -> RecordEvidence:
    """One cited record's verbatim text and the quotes to highlight."""
    return record_evidence(scope, record_id, extractor=extractor, version_id=version_id)


@router.get("/records/{record_id}/text-versions", response_model=list[TextVersion])
def record_text_versions(record_id: str, scope: ScopeDep) -> list[TextVersion]:
    """Every appended wording of one record, oldest first."""
    return scope.text_versions(record_id)


@router.get("/documents/{record_id}/versions", response_model=list[RecordVersion])
@router.get("/amendments/{record_id}/versions", response_model=list[RecordVersion])
def record_versions(record_id: str, scope: ScopeDep) -> list[RecordVersion]:
    """The recorded wordings a stored record can be replayed with."""
    return recorded_versions(scope, record_id=record_id)


@router.put("/documents/{record_id}/text", response_model=Document)
@router.put("/amendments/{record_id}/text", response_model=Amendment)
def replace_record_text(
    body: TextRequest, record_id: str, scope: ScopeDep
) -> Document | Amendment:
    """Store the text a counselor loaded, then read the record back."""
    return replace_text(scope, record_id=record_id, text=body.text)
