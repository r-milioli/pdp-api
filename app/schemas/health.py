from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    ixbrowser_reachable: bool
    open_profiles: list[int]
    uptime_s: int