import json
import logging
import logging.config
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_context: ContextVar[str] = ContextVar("request_id", default="-")
_record_factory = logging.getLogRecordFactory()


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        log: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        if record.exc_info:
            log["exception"] = self.formatException(record.exc_info)
        return json.dumps(log)


def configure_logging(level: str) -> None:
    def record_factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
        record = _record_factory(*args, **kwargs)
        record.request_id = request_id_context.get()
        return record

    logging.setLogRecordFactory(record_factory)
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "formatter": "json",
                }
            },
            "formatters": {"json": {"()": JsonFormatter}},
            "root": {"handlers": ["console"], "level": level.upper()},
        }
    )

