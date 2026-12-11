import logging
from uuid import uuid4

from fastapi import FastAPI, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from apps.api.app.config import get_settings
from apps.api.app.logging_config import configure_logging, request_id_context

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)


class RequestIdMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        incoming = next(
            (value for key, value in scope.get("headers", []) if key.lower() == b"x-request-id"),
            b"",
        )
        request_id = (
            incoming.decode("ascii")
            if 1 <= len(incoming) <= 128 and all(33 <= byte <= 126 for byte in incoming)
            else uuid4().hex
        )
        token = request_id_context.set(request_id)

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"].append((b"x-request-id", request_id.encode("ascii")))
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            request_id_context.reset(token)


app = FastAPI()
app.add_middleware(RequestIdMiddleware)


@app.get("/health")
def health() -> Response:
    logger.info("health endpoint handled")
    return Response()

