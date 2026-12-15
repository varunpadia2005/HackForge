import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from apps.api.app.main import app

client = TestClient(app)
SCHEMA_PATH = Path(__file__).resolve().parents[2] / "packages" / "shared-schemas" / "openapi.json"


@pytest.mark.parametrize(
    ("method", "path", "kwargs"),
    [
        ("get", "/hackathons", {}),
        ("get", "/hackathons/42", {}),
        ("post", "/hackathons/42/ideas", {}),
        ("post", "/ideas/from-url", {"json": {"url": "https://example.org/event"}}),
        ("get", "/idea-jobs/7", {}),
        ("get", "/hackathons/42/ideas", {}),
        ("get", "/vault", {"cookies": {"device_id": "device-123"}}),
        ("post", "/vault", {"json": {"idea_id": 7}, "cookies": {"device_id": "device-123"}}),
        (
            "patch",
            "/vault/7",
            {"json": {"status": "applied"}, "cookies": {"device_id": "device-123"}},
        ),
        ("delete", "/vault/7", {"cookies": {"device_id": "device-123"}}),
        ("get", "/sources/health", {}),
    ],
)
def test_contract_routes_return_shared_501_error(
    method: str, path: str, kwargs: dict[str, object]
) -> None:
    response = client.request(method, path, **kwargs)

    assert response.status_code == 501
    assert response.json() == {
        "error": {"code": "not_implemented", "message": "This endpoint is not implemented yet."}
    }


def test_invalid_filter_uses_shared_error_model() -> None:
    response = client.get("/hackathons", params={"min_score": 101})

    assert response.status_code == 422
    assert set(response.json()) == {"error"}
    error = response.json()["error"]
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == "validation_error"
    assert error["message"] == "Request validation failed."
    assert error["details"][0]["loc"] == ["query", "min_score"]


def test_unknown_route_uses_shared_error_model() -> None:
    response = client.get("/not-a-route")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_cors_allows_credentials_for_configured_web_origin() -> None:
    response = client.options(
        "/health",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"},
    )

    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert response.headers["access-control-allow-credentials"] == "true"


def test_cors_does_not_allow_unconfigured_origin() -> None:
    response = client.options(
        "/health",
        headers={"Origin": "https://outside.example", "Access-Control-Request-Method": "GET"},
    )

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_openapi_schema_is_up_to_date() -> None:
    expected = json.dumps(app.openapi(), sort_keys=True, separators=(",", ":")) + "\n"

    assert SCHEMA_PATH.read_text(encoding="utf-8") == expected, (
        "Run `make openapi` and commit the generated schema."
    )


def test_openapi_documents_filters_cookies_and_error_codes() -> None:
    schema = app.openapi()
    hackathons = schema["paths"]["/hackathons"]["get"]
    parameter_names = {parameter["name"] for parameter in hackathons["parameters"]}

    assert {
        "mode",
        "city",
        "free_only",
        "student_eligible",
        "team_size",
        "min_cash_prize",
        "min_score",
        "deadline_before",
        "include_closed",
        "q",
        "sort",
        "cursor",
        "limit",
    } <= parameter_names
    include_closed = next(p for p in hackathons["parameters"] if p["name"] == "include_closed")
    assert include_closed["schema"]["default"] is False
    assert "device_id" in {
        parameter["name"] for parameter in schema["paths"]["/vault"]["get"]["parameters"]
    }
    assert {"404", "422", "429", "501"} <= set(hackathons["responses"])
