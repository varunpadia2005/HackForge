from fastapi.testclient import TestClient

from apps.api.app.main import app


def test_health_returns_200() -> None:
    response = TestClient(app).get("/health")

    assert response.status_code == 200

