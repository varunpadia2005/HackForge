import logging
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from apps.api.app.config import get_settings
from apps.api.app.logging_config import configure_logging, request_id_context
from apps.api.app.routers import router
from apps.api.app.schemas import ErrorDetail, ErrorResponse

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
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.web_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestIdMiddleware)
app.include_router(router)


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = {
        404: "not_found",
        422: "validation_error",
        429: "rate_limited",
        501: "not_implemented",
    }.get(exc.status_code, "http_error")
    body = ErrorResponse(error=ErrorDetail(code=code, message=str(exc.detail)))
    return JSONResponse(
        status_code=exc.status_code, content=jsonable_encoder(body.model_dump(exclude_none=True))
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorDetail(
            code="validation_error",
            message="Request validation failed.",
            details=list(exc.errors()),
        )
    )
    return JSONResponse(
        status_code=422, content=jsonable_encoder(body.model_dump(exclude_none=True))
    )


@app.exception_handler(Exception)
async def internal_error_handler(request: Request, exc: Exception) -> JSONResponse:
    body = ErrorResponse(error=ErrorDetail(code="internal_error", message="Internal server error."))
    return JSONResponse(
        status_code=500, content=jsonable_encoder(body.model_dump(exclude_none=True))
    )


@app.get("/health")
def health() -> Response:
    logger.info("health endpoint handled")
    return Response()
