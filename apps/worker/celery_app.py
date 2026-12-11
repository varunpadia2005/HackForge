from celery import Celery

from apps.api.app.config import get_settings

celery_app = Celery(
    "hackforge",
    broker=get_settings().redis_url,
    include=["apps.worker.tasks"],
)

