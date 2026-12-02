from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Request

from app import __version__
from app.ixbrowser.client import IxBrowserClient
from app.ixbrowser.profile_manager import ProfileManager
from app.schemas.health import HealthResponse
from app.security.api_key import require_api_key

router = APIRouter(prefix="/v1", tags=["health"])


@router.get("/health", response_model=HealthResponse, dependencies=[Depends(require_api_key)])
async def health(request: Request) -> HealthResponse:
    profiles: ProfileManager = request.app.state.profile_manager
    started_at: float = request.app.state.started_at
    client = IxBrowserClient()
    reachable = await client.ping()
    return HealthResponse(
        status="ok" if reachable else "degraded",
        version=__version__,
        ixbrowser_reachable=reachable,
        open_profiles=profiles.open_profile_ids(),
        uptime_s=int(time.time() - started_at),
    )