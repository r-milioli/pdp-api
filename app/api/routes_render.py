from __future__ import annotations

import time

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.api.deps import get_render_service, get_request_id
from app.render.service import RenderService
from app.schemas.errors import BridgeError, ErrorBody
from app.schemas.render import RenderRequest, RenderResponse
from app.security.api_key import require_api_key

router = APIRouter(prefix="/v1", tags=["render"])


@router.post(
    "/render",
    response_model=RenderResponse,
    responses={400: {"model": ErrorBody}, 401: {"model": ErrorBody}, 422: {"model": ErrorBody}},
    dependencies=[Depends(require_api_key)],
)
async def render(
    body: RenderRequest,
    request_id: str = Depends(get_request_id),
    service: RenderService = Depends(get_render_service),
) -> RenderResponse | JSONResponse:
    started = time.perf_counter()
    try:
        return await service.render(body, request_id)
    except BridgeError as exc:
        elapsed = int((time.perf_counter() - started) * 1000)
        payload = exc.to_body(request_id, elapsed_ms=elapsed)
        return JSONResponse(status_code=exc.http_code, content=payload.model_dump())