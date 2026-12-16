"""The family listing, import, export, people and roster routes."""

from fastapi import APIRouter

from app.core.access import (
    DocumentMeta,
    FamilyRoster,
    InvalidBundle,
    Person,
    list_families,
    resolve_scope,
)
from app.core.bundles import FamilyBundle, export_bundle, import_bundle
from app.deps import ConnectionDep, ScopeDep
from app.schemas import FamilySummary

router = APIRouter(prefix="/api/families", tags=["families"])


@router.get("", response_model=list[FamilySummary])
def families(connection: ConnectionDep) -> list[FamilySummary]:
    """Every family ID in the roster, and nothing else.

    A counselor picks a family before any text is read, so the listing
    carries IDs only: no people, no documents, no amendment status.
    """
    return [
        FamilySummary(family_id=family_id) for family_id in list_families(connection)
    ]


@router.post("/{family_id}/import", response_model=FamilyBundle)
def import_family(
    bundle: FamilyBundle,
    family_id: str,
    connection: ConnectionDep,
) -> FamilyBundle:
    """Upload one family's data as a bundle, then read it back.

    The whole bundle is validated before a row is written. The path and
    the bundle must name the same family, and an ID that already belongs
    to another family is rejected instead of re-homed.
    """
    if bundle.family_id != family_id:
        raise InvalidBundle("the bundle names another family than the request")
    import_bundle(connection, bundle=bundle)
    scope = resolve_scope(connection, family_id=family_id)
    return export_bundle(scope)


@router.get("/{family_id}/people", response_model=list[Person])
def list_people(scope: ScopeDep) -> list[Person]:
    """Every person in the authorized family."""
    return scope.people()


@router.get("/{family_id}/roster", response_model=FamilyRoster)
def family_roster(scope: ScopeDep) -> FamilyRoster:
    """People and the explicit edges between them, for the family tree."""
    return scope.roster()


@router.get("/{family_id}/documents", response_model=list[DocumentMeta])
def list_documents(scope: ScopeDep) -> list[DocumentMeta]:
    """Every document in this family, without loading any text."""
    return scope.document_meta()


@router.get("/{family_id}/export", response_model=FamilyBundle)
def export_family(scope: ScopeDep) -> FamilyBundle:
    """One family's bundle. Every part is read through the same scope.

    The response is the same shape the import route accepts, so a
    downloaded family can be uploaded again unchanged.
    """
    return export_bundle(scope)
