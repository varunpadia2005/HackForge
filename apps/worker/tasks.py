from apps.worker.celery_app import celery_app


@celery_app.task(name="hackforge.noop")  # type: ignore[untyped-decorator]
def noop() -> str:
    return "ok"

