"""The workbench reads and writes the React app needs, at the HTTP surface.

The app asks four questions the preview does not answer on its own: who is in
the family and how they are related, what one cited record says, which
recorded amendment wordings can be loaded, and how to replace that text. Each
one is authorized by the same `FamilyScope` as the rest of the API.
"""

from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.core.records import AS_ISSUED_TEXT
from app.extraction.fixtures import V18_AMENDMENT
from app.main import create_app
from app.storage import db
from app.storage.seed import seed_database
from app.storage.seed_data import F71_LEAKAGE_MARKER

F17 = "F17"
F71 = "F71"
A1 = "A1"
MAYA = "F17-P2"
ELI = "F17-P3"
JO = "F17-P4"
PARENT = "F17-P1"


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    """Test client over a freshly seeded temporary database."""
    settings = Settings(database_path=tmp_path / "kinrecall.db")
    db.initialize(settings.database_path)
    with closing(db.connect(settings.database_path)) as connection, connection:
        seed_database(connection)
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def preview(client: TestClient, family_id: str = F17) -> dict:
    """POST a preview for amendment A1 and return the JSON payload."""
    response = client.post(
        f"/api/families/{family_id}/previews", json={"amendment_id": A1}
    )
    assert response.status_code == 200, response.text
    return response.json()


def routes_by_person(payload: dict) -> dict[str, str]:
    """Map each reviewed person ID to their routed review type."""
    return {review["person_id"]: review["route"] for review in payload["reviews"]}


def test_the_roster_lists_one_family_and_the_edges_inside_it(client: TestClient):
    payload = client.get(f"/api/families/{F17}/roster").json()

    assert payload["family_id"] == F17
    assert [person["person_id"] for person in payload["people"]] == [
        PARENT,
        MAYA,
        ELI,
        JO,
    ]
    assert payload["links"] == [
        {"person_id": MAYA, "relative_person_id": PARENT, "relationship": "child_of"},
        {"person_id": ELI, "relative_person_id": PARENT, "relationship": "child_of"},
        {"person_id": JO, "relative_person_id": PARENT, "relationship": "child_of"},
    ]
    assert F71_LEAKAGE_MARKER not in str(payload)


def test_the_roster_never_names_another_family(client: TestClient):
    payload = client.get(f"/api/families/{F71}/roster").json()

    assert [person["person_id"] for person in payload["people"]] == ["F71-P1"]
    assert payload["links"] == []
    assert not any(
        person["person_id"].startswith("F17") for person in payload["people"]
    )


def test_a_cited_record_returns_its_text_and_the_span_of_each_quote(
    client: TestClient,
):
    payload = client.get(f"/api/families/{F17}/records/R2/evidence").json()

    assert payload["record_kind"] == "report"
    assert payload["person_id"] == MAYA
    assert payload["text"] == "Targeted familial analysis for V17 was negative."
    assert payload["source_location"] == "seed/f17#R2"
    assert payload["quotes"], "a readable record must offer a quote to highlight"
    for quote in payload["quotes"]:
        assert payload["text"][quote["start"] : quote["end"]] == quote["quote"]
        assert quote["locator"].startswith("paragraph ")
    assert "test_result" in payload["quotes"][0]["claims"]


def test_the_amendment_returns_the_sentence_it_revises_with(client: TestClient):
    payload = client.get(f"/api/families/{F17}/records/{A1}/evidence").json()

    assert payload["record_kind"] == "amendment"
    assert payload["document_type"] == "amendment"
    assert payload["person_id"] is None
    quoted = " ".join(quote["quote"] for quote in payload["quotes"])
    assert "revised from likely pathogenic to a variant of uncertain significance" in (
        quoted
    )
    assert any(
        "revised_classification" in quote["claims"] for quote in payload["quotes"]
    )


def test_another_familys_record_is_refused_without_its_text(client: TestClient):
    response = client.get(f"/api/families/{F17}/records/R71-1/evidence")

    assert response.status_code == 409
    assert response.json()["code"] == "conflicting_ids"
    assert F71_LEAKAGE_MARKER not in response.text
    assert "Familial V71" not in response.text


def test_the_recorded_versions_offer_the_text_extraction_has_a_draft_for(
    client: TestClient,
):
    payload = client.get(f"/api/families/{F17}/amendments/{A1}/versions").json()

    assert [version["version_id"] for version in payload] == [
        "as-issued",
        "v18",
        "format-only",
    ]
    assert payload[0]["text"] == AS_ISSUED_TEXT
    assert payload[1]["text"] == V18_AMENDMENT


def test_another_familys_amendment_offers_no_versions(client: TestClient):
    response = client.get(f"/api/families/{F71}/amendments/{A1}/versions")

    assert response.status_code == 409
    assert F71_LEAKAGE_MARKER not in response.text


def test_replacing_the_text_changes_the_preview_and_restoring_brings_it_back(
    client: TestClient,
):
    before = preview(client)
    assert routes_by_person(before) == {
        MAYA: "review_discharge",
        ELI: "reconcile_active",
        JO: "missing_evidence",
    }

    replaced = client.put(
        f"/api/families/{F17}/amendments/{A1}/text", json={"text": V18_AMENDMENT}
    )
    assert replaced.status_code == 200
    assert replaced.json()["original_text"] == V18_AMENDMENT
    assert replaced.json()["status"] == "uploaded"

    changed = preview(client)
    assert changed["gate"]["status"] == "outside_trigger"
    assert changed["gate"]["reason"] == "finding_mismatch"
    assert changed["gate"]["amendment_finding"] == "V18"
    assert changed["gate"]["report_finding"] == "V17"
    assert changed["reviews"] == []

    restored = client.put(
        f"/api/families/{F17}/amendments/{A1}/text", json={"text": AS_ISSUED_TEXT}
    )
    assert restored.status_code == 200

    after = preview(client)
    assert after["gate"]["status"] == "qualifies"
    assert routes_by_person(after) == routes_by_person(before)


def test_an_unrecorded_replacement_shows_the_issue_instead_of_a_worklist(
    client: TestClient,
):
    text = "Amendment to R1. The classification of V17 has changed."
    assert (
        client.put(
            f"/api/families/{F17}/amendments/{A1}/text", json={"text": text}
        ).status_code
        == 200
    )

    payload = preview(client)

    assert payload["gate"]["status"] == "outside_trigger"
    assert payload["gate"]["reason"] == "incomplete_extraction"
    assert payload["reviews"] == []
    assert [issue["code"] for issue in payload["issues"]] == ["unsupported_fixture"]
    assert payload["issues"][0]["record_id"] == A1


def test_blank_text_is_not_an_amendment(client: TestClient):
    response = client.put(
        f"/api/families/{F17}/amendments/{A1}/text", json={"text": ""}
    )

    assert response.status_code == 422


def test_a_mismatched_input_cannot_assign_the_review_it_no_longer_routes(
    client: TestClient,
):
    client.put(
        f"/api/families/{F17}/amendments/{A1}/text", json={"text": V18_AMENDMENT}
    )

    response = client.post(
        f"/api/families/{F17}/reviews",
        json={
            "amendment_id": A1,
            "person_id": MAYA,
            "review_type": "review_discharge",
            "reviewer": "Dr Ada Chen",
            "owner": "Inherited heart service",
        },
    )

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_an_assignment_survives_a_restore_and_a_reload(client: TestClient):
    created = client.post(
        f"/api/families/{F17}/reviews",
        json={
            "amendment_id": A1,
            "person_id": MAYA,
            "review_type": "review_discharge",
            "reviewer": "Dr Ada Chen",
            "owner": "Inherited heart service",
        },
    )
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["decision"] == "assign"
    assert task["owner"] == "Inherited heart service"
    assert task["source_refs"] == ["R1", "R2", "R3", "A1"]

    client.put(
        f"/api/families/{F17}/amendments/{A1}/text", json={"text": V18_AMENDMENT}
    )
    mismatched = preview(client)
    assert mismatched["gate"]["status"] == "outside_trigger"
    kept = {review["person_id"]: review for review in mismatched["reviews"]}
    assert kept[MAYA]["task_id"] == task["task_id"], (
        "a replacement input must not hide an assigned review"
    )

    client.put(
        f"/api/families/{F17}/amendments/{A1}/text", json={"text": AS_ISSUED_TEXT}
    )
    reloaded = client.get(f"/api/families/{F17}/reviews/{task['task_id']}").json()
    assert [entry["action"] for entry in reloaded["history"]] == ["assigned"]
    assert reloaded["evidence"][0]["reference"]["quote"] == (
        "HCM panel. Our finding V17 in MYBPC3 is classified as likely pathogenic. "
        "No second pathogenic or likely pathogenic finding was reported."
    )

    routed = {review["person_id"]: review for review in preview(client)["reviews"]}
    assert routed[MAYA]["task_id"] == task["task_id"]


def test_one_amendment_can_be_read_with_its_text(client: TestClient):
    payload = client.get(f"/api/families/{F17}/amendments/{A1}").json()

    assert payload["amendment_id"] == A1
    assert payload["names_report_id"] == "R1"
    assert "revised from likely pathogenic" in payload["original_text"]


def test_another_familys_amendment_text_is_refused(client: TestClient):
    response = client.get(f"/api/families/{F71}/amendments/{A1}")

    assert response.status_code == 409
    assert F71_LEAKAGE_MARKER not in response.text


def replace_record(client: TestClient, record_id: str, text: str) -> None:
    """Replace one report's text and assert the response echoes it."""
    response = client.put(
        f"/api/families/{F17}/documents/{record_id}/text", json={"text": text}
    )
    assert response.status_code == 200, response.text
    assert response.json()["original_text"] == text


def test_a_declined_result_contradicts_the_discharge_that_relied_on_it(
    client: TestClient,
):
    from app.extraction.fixtures import DECLINED_R2

    replace_record(client, "R2", DECLINED_R2)

    payload = preview(client)

    assert routes_by_person(payload)[MAYA] == "manual_review"
    reason = next(
        review["reason"] for review in payload["reviews"] if review["person_id"] == MAYA
    )
    assert "the discharge states the amended finding was absent" in reason
    assert "not_tested" in reason


def test_a_discharge_from_another_service_leaves_the_hcm_plan_undocumented(
    client: TestClient,
):
    from app.extraction.fixtures import ORTHOPEDIC_R3

    replace_record(client, "R3", ORTHOPEDIC_R3)

    payload = preview(client)

    assert routes_by_person(payload)[MAYA] == "missing_evidence"
    reason = next(
        review["reason"] for review in payload["reviews"] if review["person_id"] == MAYA
    )
    assert "names no HCM plan" in reason


def test_restoring_the_record_restores_the_route(client: TestClient):
    from app.extraction.fixtures import DECLINED_R2

    replace_record(client, "R2", DECLINED_R2)
    assert routes_by_person(preview(client))[MAYA] == "manual_review"

    restored = client.get(f"/api/families/{F17}/documents/R2/versions").json()
    assert [version["version_id"] for version in restored] == ["as-stored", "declined"]
    replace_record(client, "R2", restored[0]["text"])

    assert routes_by_person(preview(client))[MAYA] == "review_discharge"


def test_a_record_without_a_recorded_version_offers_none(client: TestClient):
    assert client.get(f"/api/families/{F17}/documents/R1/versions").json() == []


def test_another_familys_record_is_not_editable(client: TestClient):
    versions = client.get(f"/api/families/{F17}/documents/R71-1/versions")
    assert versions.status_code == 409
    assert F71_LEAKAGE_MARKER not in versions.text

    refused = client.put(
        f"/api/families/{F17}/documents/R71-1/text",
        json={"text": "Familial V17 was absent."},
    )
    assert refused.status_code == 409
    assert F71_LEAKAGE_MARKER not in refused.text


def test_replacing_a_record_leaves_the_frozen_evidence_of_a_task_intact(
    client: TestClient,
):
    from app.extraction.fixtures import DECLINED_R2

    task = client.post(
        f"/api/families/{F17}/reviews",
        json={
            "amendment_id": A1,
            "person_id": MAYA,
            "review_type": "review_discharge",
            "reviewer": "Dr Ada Chen",
            "owner": "Inherited heart service",
        },
    ).json()

    replace_record(client, "R2", DECLINED_R2)

    reloaded = client.get(f"/api/families/{F17}/reviews/{task['task_id']}").json()
    frozen = {
        snapshot["reference"]["document_id"]: snapshot["reference"]["quote"]
        for snapshot in reloaded["evidence"]
    }
    assert frozen["R2"] == "Targeted familial analysis for V17 was negative."

    after = preview(client)
    maya_routes = {
        review["route"] for review in after["reviews"] if review["person_id"] == MAYA
    }
    assert maya_routes == {"manual_review", "review_discharge"}, (
        "the new route and the kept assignment are both listed"
    )
