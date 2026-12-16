"""Health endpoint reports service status and database reachability."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_health_ok(tmp_path):
    app = create_app(Settings(database_path=tmp_path / "kinrecall.db"))
    with TestClient(app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "kinrecall-api",
        "version": "0.1.0",
        "database": "ok",
    }


def test_health_degraded(tmp_path):
    app = create_app(Settings(database_path=tmp_path / "kinrecall.db"))
    with TestClient(app) as client:
        blocker = tmp_path / "not_a_directory"
        blocker.write_text("blocked")
        app.state.settings = Settings(database_path=blocker / "kinrecall.db")
        response = client.get("/api/health")
    assert response.status_code == 503
    assert response.json() == {
        "status": "degraded",
        "service": "kinrecall-api",
        "version": "0.1.0",
        "database": "error",
    }
