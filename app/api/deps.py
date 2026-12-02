from __future__ import annotations

import uuid

from fastapi import Header, Request

from app.ixbrowser.profile_manager import ProfileManager
from app.render.service import RenderService


def get_request_id(x_request_id: str | None = Header(default=None, alias="X-Request-Id")) -> str:
    if x_request_id and x_request_id.strip():
        return x_request_id.strip()
    return uuid.uuid4().hex


def get_profile_manager(request: Request) -> ProfileManager:
    return request.app.state.profile_manager


def get_render_service(request: Request) -> RenderService:
    return request.app.state.render_service