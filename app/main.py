from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import __version__
from app.api.routes_health import router as health_router
from app.api.routes_render import router as render_router
from app.config import get_app_config, get_settings
from app.ixbrowser.profile_manager import ProfileManager
from app.logging_setup import setup_logging
from app.render.service import RenderService
from app.schemas.errors import BridgeError, ErrorBody, ErrorDetail, RETRYABLE

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    config = get_app_config()
    setup_logging(config)
    profiles = ProfileManager(config)
    await profiles.start()
    app.state.profile_manager = profiles
    app.state.render_service = RenderService(config, profiles)
    app.state.started_at = time.time()
    settings = get_settings()
    logger.info(
        "ixBrowser Bridge %s ouvindo em %s:%s",
        __version__,
        settings.bridge_host,
        settings.bridge_port,
    )
    try:
        yield
    finally:
        logger.info("Encerrando Bridge; fechando perfis abertos pela Bridge")
        await profiles.stop()


app = FastAPI(
    title="ixBrowser Bridge",
    version=__version__,
    lifespan=lifespan,
)


@app.exception_handler(BridgeError)
async def bridge_error_handler(request: Request, exc: BridgeError) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or request.headers.get(
        "X-Request-Id", "unknown"
    )
    body = exc.to_body(str(request_id))
    return JSONResponse(status_code=exc.http_code, content=body.model_dump())


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    request_id = request.headers.get("X-Request-Id", "unknown")
    # Mensagem curta sem dump completo de body (pode conter dados sensíveis)
    messages = []
    for err in exc.errors():
        loc = ".".join(str(x) for x in err.get("loc", ()))
        messages.append(f"{loc}: {err.get('msg')}")
    detail = ErrorDetail(
        code="invalid_request",
        message="; ".join(messages)[:500] or "Requisição inválida",
        retryable=RETRYABLE["invalid_request"],
    )
    body = ErrorBody(request_id=request_id, error=detail)
    return JSONResponse(status_code=400, content=body.model_dump())


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Erro interno não tratado")
    request_id = request.headers.get("X-Request-Id", "unknown")
    body = ErrorBody(
        request_id=request_id,
        error=ErrorDetail(
            code="internal_error",
            message="Erro interno da Bridge",
            retryable=True,
        ),
    )
    return JSONResponse(status_code=500, content=body.model_dump())


app.include_router(render_router)
app.include_router(health_router)


def run() -> None:
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host=settings.bridge_host,
        port=settings.bridge_port,
        reload=False,
    )


if __name__ == "__main__":
    run()