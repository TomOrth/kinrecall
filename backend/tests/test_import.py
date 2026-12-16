"""The family upload route, at the HTTP surface.

One bundle goes in, one family comes out, and the roster's family isolation
survives the write. The tests build every bundle from a real export, so the
shape the import accepts is the shape the export emits.
"""

import copy
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.storage import db
from app.storage.seed import seed_database
from app.storage.seed_data import F71_LEAKAGE_MARKER

F17 = "F17"
F99 = "F99"


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    """Test client over a freshly seeded temporary database."""
    settings = Settings(database_path=tmp_path / "kinrecall.db")
    db.initialize(settings.database_path)
    with closing(db.connect(settings.database_path)) as connection, connection:
        seed_database(connection)
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def exported_f17(client: TestClient) -> dict[str, Any]:
    """The F17 family export bundle, asserted successful."""
    response = client.get(f"/api/families/{F17}/export")
    assert response.status_code == 200
    return response.json()


def new_family_bundle(export: dict[str, Any]) -> dict[str, Any]:
    """Re-key one family's export onto fresh IDs, as an upload would.

    Every ID moves, so nothing in the new bundle collides with a stored row,
    and the texts are reworded to match their new record IDs.
    """
    bundle = copy.deepcopy(export)
    bundle["family_id"] = F99
    people = {
        person["person_id"]: f"F99-P{index + 1}"
        for index, person in enumerate(bundle["people"])
    }
    documents = {
        document["document_id"]: f"R9{index + 1}"
        for index, document in enumerate(bundle["documents"])
    }
    amendments = {
        amendment["amendment_id"]: f"A9{index + 1}"
        for index, amendment in enumerate(bundle["amendments"])
    }
    for person in bundle["people"]:
        person["person_id"] = people[person["person_id"]]
    for link in bundle["links"]:
        link["person_id"] = people[link["person_id"]]
        link["relative_person_id"] = people[link["relative_person_id"]]
    for document in bundle["documents"]:
        document["document_id"] = documents[document["document_id"]]
        document["person_id"] = people[document["person_id"]]
    for amendment in bundle["amendments"]:
        amendment["amendment_id"] = amendments[amendment["amendment_id"]]
        if amendment["names_report_id"] is not None:
            amendment["names_report_id"] = documents[amendment["names_report_id"]]
    texts = bundle["documents"] + bundle["amendments"]
    for record in texts:
        record["original_text"] = (
            record["original_text"].replace("F17", F99).replace("R1", "R91")
        )
    return bundle


def test_an_uploaded_family_is_stored_and_listed(client: TestClient):
    bundle = new_family_bundle(exported_f17(client))

    response = client.post(f"/api/families/{F99}/import", json=bundle)

    assert response.status_code == 200
    stored = response.json()
    assert stored["family_id"] == F99
    assert len(stored["people"]) == 4
    assert len(stored["documents"]) == 6
    assert len(stored["amendments"]) == 1
    assert F71_LEAKAGE_MARKER not in response.text

    listed = client.get("/api/families").json()
    assert [family["family_id"] for family in listed] == ["F17", "F71", F99]

    roster = client.get(f"/api/families/{F99}/roster").json()
    assert [person["person_id"] for person in roster["people"]] == [
        "F99-P1",
        "F99-P2",
        "F99-P3",
        "F99-P4",
    ]
    assert all(link["person_id"].startswith("F99-") for link in roster["links"])

    amendment = client.get(f"/api/families/{F99}/amendments").json()
    assert [row["amendment_id"] for row in amendment] == ["A91"]


def test_importing_the_same_bundle_twice_writes_the_same_rows(
    client: TestClient,
):
    bundle = new_family_bundle(exported_f17(client))

    first = client.post(f"/api/families/{F99}/import", json=bundle)
    second = client.post(f"/api/families/{F99}/import", json=bundle)

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json() == first.json()
    listed = client.get("/api/families").json()
    assert [family["family_id"] for family in listed].count(F99) == 1


def test_a_bundle_that_names_another_family_is_refused(
    client: TestClient,
):
    bundle = new_family_bundle(exported_f17(client))
    bundle["family_id"] = "F98"

    response = client.post(f"/api/families/{F99}/import", json=bundle)

    assert response.status_code == 400
    assert response.json()["code"] == "invalid_bundle"
    assert F99 not in [row["family_id"] for row in client.get("/api/families").json()]


def test_a_bundle_that_reuses_another_familys_id_is_refused(
    client: TestClient,
):
    bundle = new_family_bundle(exported_f17(client))
    bundle["people"][0]["person_id"] = "F17-P1"

    response = client.post(f"/api/families/{F99}/import", json=bundle)

    assert response.status_code == 409
    assert response.json()["code"] == "conflicting_ids"
    assert F99 not in [row["family_id"] for row in client.get("/api/families").json()]


def test_a_bundle_with_a_duplicate_id_writes_nothing(client: TestClient):
    bundle = new_family_bundle(exported_f17(client))
    bundle["people"].append(dict(bundle["people"][0]))

    response = client.post(f"/api/families/{F99}/import", json=bundle)

    assert response.status_code == 400
    assert response.json()["code"] == "invalid_bundle"
    assert F99 not in [row["family_id"] for row in client.get("/api/families").json()]


def test_a_document_may_not_name_a_person_outside_the_family(
    client: TestClient,
):
    bundle = new_family_bundle(exported_f17(client))
    bundle["documents"][0]["person_id"] = "F17-P2"

    response = client.post(f"/api/families/{F99}/import", json=bundle)

    assert response.status_code == 400
    assert response.json()["code"] == "invalid_bundle"
    assert F99 not in [row["family_id"] for row in client.get("/api/families").json()]


def test_a_roster_edge_may_not_name_a_person_outside_the_family(
    client: TestClient,
):
    bundle = new_family_bundle(exported_f17(client))
    bundle["links"][0]["relative_person_id"] = "F71-P1"

    response = client.post(f"/api/families/{F99}/import", json=bundle)

    assert response.status_code == 400
    assert response.json()["code"] == "invalid_bundle"
    assert F99 not in [row["family_id"] for row in client.get("/api/families").json()]


def test_a_bundle_without_people_is_refused(client: TestClient):
    bundle = new_family_bundle(exported_f17(client))
    bundle["people"] = []

    response = client.post(f"/api/families/{F99}/import", json=bundle)

    assert response.status_code == 422


def test_an_uploaded_family_is_read_verbatim_and_reports_unread_extraction(
    client: TestClient,
):
    """Offline, a new family's texts have no recorded draft.

    The records are stored and shown word for word, and the preview says the
    input was not read as a typed event rather than inventing a route.
    """
    bundle = new_family_bundle(exported_f17(client))
    assert client.post(f"/api/families/{F99}/import", json=bundle).status_code == 200

    document = client.get(f"/api/families/{F99}/documents/R91").json()
    assert document["original_text"].startswith("HCM panel.")

    preview = client.post(
        f"/api/families/{F99}/previews", json={"amendment_id": "A91"}
    ).json()
    assert preview["gate"]["reason"] == "incomplete_extraction"
    codes = {issue["code"] for issue in preview["issues"]}
    assert "unsupported_fixture" in codes
    assert preview["reviews"] == []


def test_a_report_and_an_amendment_may_not_share_an_id(client: TestClient):
    bundle = new_family_bundle(exported_f17(client))
    bundle["documents"][0]["document_id"] = bundle["amendments"][0]["amendment_id"]

    response = client.post(f"/api/families/{F99}/import", json=bundle)

    assert response.status_code == 400
    assert response.json()["code"] == "invalid_bundle"
    assert F99 not in [row["family_id"] for row in client.get("/api/families").json()]


def test_a_report_may_not_reuse_another_familys_amendment_id(client: TestClient):
    bundle = new_family_bundle(exported_f17(client))
    bundle["documents"][0]["document_id"] = "A1"

    response = client.post(f"/api/families/{F99}/import", json=bundle)

    assert response.status_code == 409
    assert response.json()["code"] == "conflicting_ids"
    assert F99 not in [row["family_id"] for row in client.get("/api/families").json()]


def test_a_bundle_of_people_only_is_accepted(client: TestClient):
    bundle = new_family_bundle(exported_f17(client))
    bundle["documents"] = []
    bundle["amendments"] = []

    response = client.post(f"/api/families/{F99}/import", json=bundle)

    assert response.status_code == 200
    assert response.json()["documents"] == []
    assert response.json()["amendments"] == []


def test_a_report_may_not_reuse_an_amendment_id_stored_in_the_family(
    client: TestClient,
):
    amendments_only = new_family_bundle(exported_f17(client))
    amendments_only["documents"] = []
    amendments_only["amendments"] = [amendments_only["amendments"][0]]
    amendments_only["amendments"][0]["amendment_id"] = "X1"
    amendments_only["amendments"][0]["names_report_id"] = None
    first = client.post(f"/api/families/{F99}/import", json=amendments_only)
    assert first.status_code == 200

    documents_only = new_family_bundle(exported_f17(client))
    documents_only["amendments"] = []
    documents_only["documents"] = [documents_only["documents"][0]]
    documents_only["documents"][0]["document_id"] = "X1"

    second = client.post(f"/api/families/{F99}/import", json=documents_only)

    assert second.status_code == 400
    assert second.json()["code"] == "invalid_bundle"
