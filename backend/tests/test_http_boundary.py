"""The HTTP boundary: input validation, verbatim storage and app wiring."""

from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.extraction.fixtures import FixtureExtractor
from app.main import create_app
from app.storage import db
from app.storage.seed import seed_database
from app.storage.seed_data import DEMO_SEED

F17 = "F17"
A1 = "A1"
R1 = "R1"
R3 = "R3"
MAYA = "F17-P2"
R3_TEXT = {report.document_id: report.original_text for report in DEMO_SEED.reports}[R3]


def seeded_settings(tmp_path: Path) -> Settings:
    """Settings pointing at a freshly seeded temporary database."""
    settings = Settings(database_path=tmp_path / "kinrecall.db")
    db.initialize(settings.database_path)
    with closing(db.connect(settings.database_path)) as connection, connection:
        seed_database(connection)
    return settings


@pytest.fixture
def client(tmp_path: Path):
    """Test client over the seeded temporary database."""
    with TestClient(create_app(seeded_settings(tmp_path))) as test_client:
        yield test_client


def test_blank_text_is_refused_and_stores_nothing(client: TestClient):
    response = client.put(
        f"/api/families/{F17}/documents/{R3}/text", json={"text": "  \n\t"}
    )

    assert response.status_code == 422
    stored = client.get(f"/api/families/{F17}/documents/{R3}")
    assert stored.json()["original_text"] == R3_TEXT


def test_pasted_text_is_stored_verbatim(client: TestClient):
    pasted = f"  {R3_TEXT}\n"

    response = client.put(
        f"/api/families/{F17}/documents/{R3}/text", json={"text": pasted}
    )

    assert response.status_code == 200
    assert response.json()["original_text"] == pasted


def test_an_unknown_field_is_refused_on_a_preview(client: TestClient):
    response = client.post(
        f"/api/families/{F17}/previews",
        json={"amendment_id": A1, "family_id": "F71"},
    )

    assert response.status_code == 422


def test_a_blank_reviewer_is_refused(client: TestClient):
    response = client.post(
        f"/api/families/{F17}/reviews",
        json={
            "amendment_id": A1,
            "person_id": MAYA,
            "review_type": "review_discharge",
            "reviewer": "   ",
            "owner": "counselor.demo",
        },
    )

    assert response.status_code == 422


def test_version_query_must_name_a_stored_version(client: TestClient):
    response = client.get(
        f"/api/families/{F17}/records/{R1}/evidence", params={"version_id": 0}
    )

    assert response.status_code == 422


def test_one_extractor_serves_every_request(tmp_path: Path):
    app = create_app(seeded_settings(tmp_path))

    with TestClient(app) as client:
        extractor = app.state.extractor
        assert isinstance(extractor, FixtureExtractor)
        client.post(f"/api/families/{F17}/previews", json={"amendment_id": A1})
        client.get(f"/api/families/{F17}/records/{R1}/evidence")
        assert app.state.extractor is extractor
