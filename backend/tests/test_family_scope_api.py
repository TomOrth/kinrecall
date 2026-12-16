"""Family isolation from issue #4, at the HTTP surface.

The routes authorize the family in the path before any route body runs, and
every response is built from one FamilyScope.
"""

from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.storage import db
from app.storage.seed import seed_database
from app.storage.seed_data import DEMO_LABORATORY, F71_LABORATORY, F71_LEAKAGE_MARKER

F17 = "F17"
F71 = "F71"
MAYA = "F17-P2"
F71_PERSON = "F71-P1"
F71_DOCUMENT = "R71-1"


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    """Test client over a freshly seeded temporary database."""
    settings = Settings(database_path=tmp_path / "kinrecall.db")
    db.initialize(settings.database_path)
    with closing(db.connect(settings.database_path)) as connection, connection:
        seed_database(connection)
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def test_cross_family_document_request_is_rejected_by_the_api(client: TestClient):
    response = client.get(f"/api/families/{F17}/documents/{F71_DOCUMENT}")

    assert response.status_code == 409
    assert response.json()["code"] == "conflicting_ids"
    assert F71_LEAKAGE_MARKER not in response.text
    assert "Familial V71" not in response.text


def test_an_unselected_family_is_rejected_by_the_api(client: TestClient):
    response = client.get("/api/families/F99/documents")

    assert response.status_code == 403
    assert response.json()["code"] == "not_authorized"


def test_the_source_view_resolves_the_person_before_text(client: TestClient):
    rejected = client.get(f"/api/families/{F17}/people/{F71_PERSON}/documents")
    assert rejected.status_code == 409
    assert F71_LEAKAGE_MARKER not in rejected.text

    allowed = client.get(f"/api/families/{F17}/people/{MAYA}/documents")
    assert allowed.status_code == 200
    assert [document["document_id"] for document in allowed.json()] == ["R2", "R3"]


def test_the_export_carries_one_family_only(client: TestClient):
    response = client.get(f"/api/families/{F17}/export")

    assert response.status_code == 200
    body = response.json()
    assert body["family_id"] == F17
    assert [person["person_id"] for person in body["people"]] == [
        "F17-P1",
        "F17-P2",
        "F17-P3",
        "F17-P4",
    ]
    assert {document["document_id"] for document in body["documents"]} == {
        "R1",
        "R2",
        "R3",
        "R4",
        "R5",
        "R6",
    }
    assert F71_LEAKAGE_MARKER not in response.text
    assert F71_PERSON not in response.text
    assert F71_LABORATORY not in response.text

    assert {document["laboratory_id"] for document in body["documents"]} == {
        DEMO_LABORATORY,
        None,
    }, "the export carries the issuing laboratory, and a missing one is null"
    assert body["amendments"][0]["laboratory_id"] == DEMO_LABORATORY
    assert {
        (link["person_id"], link["relative_person_id"]) for link in body["links"]
    } == {
        ("F17-P2", "F17-P1"),
        ("F17-P3", "F17-P1"),
        ("F17-P4", "F17-P1"),
    }, "the export carries the roster edges, so it can be uploaded again"
    assert all("family_id" not in person for person in body["people"]), (
        "the bundle's family ID is stated once, at the top"
    )


def test_a_preview_authorizes_the_amendment_first(client: TestClient):
    conflicting = client.post(
        f"/api/families/{F71}/previews", json={"amendment_id": "A1"}
    )
    assert conflicting.status_code == 409
    assert conflicting.json()["code"] == "conflicting_ids"

    accepted = client.post(f"/api/families/{F17}/previews", json={"amendment_id": "A1"})
    assert accepted.status_code == 200
    body = accepted.json()
    assert body["family_id"] == F17
    assert body["amendment_id"] == "A1"
    assert {review["person_id"] for review in body["reviews"]} == {
        "F17-P2",
        "F17-P3",
        "F17-P4",
    }, "the endpoint must serve the routes, not only the gate verdict"
    assert all(review["reason"] for review in body["reviews"])


def test_the_family_reads_serve_people_documents_amendments_and_versions(
    client: TestClient,
):
    people = client.get(f"/api/families/{F17}/people")
    assert people.status_code == 200
    assert MAYA in [person["person_id"] for person in people.json()]

    documents = client.get(f"/api/families/{F17}/documents")
    assert documents.status_code == 200
    assert {document["document_id"] for document in documents.json()} == {
        "R1",
        "R2",
        "R3",
        "R4",
        "R5",
        "R6",
    }

    amendment = client.get(f"/api/families/{F17}/amendments/A1")
    assert amendment.status_code == 200
    assert amendment.json()["amendment_id"] == "A1"

    versions = client.get(f"/api/families/{F17}/records/A1/text-versions")
    assert versions.status_code == 200
    assert versions.json()[0]["record_id"] == "A1"
