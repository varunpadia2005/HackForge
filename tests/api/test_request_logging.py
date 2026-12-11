import json
import logging

from fastapi.testclient import TestClient
from pytest import LogCaptureFixture

from apps.api.app.logging_config import JsonFormatter
from apps.api.app.main import app


def test_request_id_is_echoed_and_added_to_in_request_log(caplog: LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        response = TestClient(app).get("/health", headers={"X-Request-ID": "request-123"})

    assert response.headers["X-Request-ID"] == "request-123"
    health_record = next(
        record for record in caplog.records if record.getMessage() == "health endpoint handled"
    )
    log = json.loads(JsonFormatter().format(health_record))
    assert log["request_id"] == "request-123"


def test_missing_request_id_is_generated() -> None:
    response = TestClient(app).get("/health")

    assert response.headers["X-Request-ID"]

