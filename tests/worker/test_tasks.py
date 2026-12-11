from apps.worker.tasks import noop


def test_noop_task_returns_ok() -> None:
    assert noop.run() == "ok"

