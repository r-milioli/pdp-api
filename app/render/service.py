from __future__ import annotations

import asyncio
import logging
import time

from app.config import AppConfig
from app.ixbrowser.profile_manager import ProfileManager
from app.render.cdp import CdpSession
from app.schemas.errors import BridgeError
from app.schemas.render import Diagnostics, RenderRequest, RenderResponse

logger = logging.getLogger(__name__)


class RenderService:
    def __init__(self, config: AppConfig, profiles: ProfileManager) -> None:
        self.config = config
        self.profiles = profiles

    def _validate_host(self, host: str) -> None:
        allowed = {h.lower() for h in self.config.allowed_hosts}
        if host.lower() not in allowed:
            raise BridgeError(
                "host_not_allowed",
                f"ixbrowser.host '{host}' fora do loopback permitido",
            )

    async def render(self, request: RenderRequest, request_id: str) -> RenderResponse:
        started = time.perf_counter()
        self._validate_host(request.ixbrowser.host)

        nav_timeout = min(request.timeout_ms, self.config.nav_timeout_ms)
        total_budget_s = self.config.total_timeout_ms / 1000.0

        async def _run() -> RenderResponse:
            state = await self.profiles.acquire_and_open(request.ixbrowser)
            try:
                async with CdpSession(state.debugging_address, self.config) as session:
                    result = await session.navigate(
                        request.url,
                        timeout_ms=nav_timeout,
                        wait_until=request.wait_until,
                        wait_ms_after_load=request.ixbrowser.wait_ms_after_load,
                        want_screenshot=request.screenshot,
                    )
            finally:
                await self.profiles.release(request.ixbrowser.profile_id)

            elapsed_ms = int((time.perf_counter() - started) * 1000)

            if result.captcha_detected:
                raise BridgeError(
                    "captcha",
                    "Página de verificação/captcha detectada",
                    profile_id=request.ixbrowser.profile_id,
                    final_url=result.final_url,
                    http_status=result.http_status,
                    title=result.title,
                    diagnostics={
                        "captcha_detected": True,
                        "blocked": False,
                    },
                    screenshot_b64=result.screenshot_b64,
                )

            if result.blocked:
                raise BridgeError(
                    "blocked",
                    "Bloqueio HTTP ou acesso negado detectado",
                    profile_id=request.ixbrowser.profile_id,
                    final_url=result.final_url,
                    http_status=result.http_status,
                    title=result.title,
                    diagnostics={
                        "captcha_detected": False,
                        "blocked": True,
                    },
                    screenshot_b64=result.screenshot_b64,
                )

            logger.info(
                "render ok request_id=%s profile_id=%s path=%s elapsed_ms=%s http_status=%s",
                request_id,
                request.ixbrowser.profile_id,
                _safe_path(request.url),
                elapsed_ms,
                result.http_status,
            )

            return RenderResponse(
                request_id=request_id,
                profile_id=request.ixbrowser.profile_id,
                final_url=result.final_url,
                http_status=result.http_status,
                title=result.title,
                html=result.html,
                screenshot_b64=result.screenshot_b64,
                diagnostics=Diagnostics(
                    captcha_detected=False,
                    blocked=False,
                ),
                elapsed_ms=elapsed_ms,
            )

        try:
            return await asyncio.wait_for(_run(), timeout=total_budget_s)
        except BridgeError as exc:
            if exc.profile_id is None:
                exc.profile_id = request.ixbrowser.profile_id
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            logger.info(
                "render error request_id=%s profile_id=%s path=%s code=%s elapsed_ms=%s",
                request_id,
                request.ixbrowser.profile_id,
                _safe_path(request.url),
                exc.code,
                elapsed_ms,
            )
            raise
        except asyncio.TimeoutError as exc:
            raise BridgeError(
                "timeout",
                f"Estourou total_timeout_ms ({self.config.total_timeout_ms})",
                profile_id=request.ixbrowser.profile_id,
            ) from exc


def _safe_path(url: str) -> str:
    from urllib.parse import urlparse

    parsed = urlparse(url)
    return f"{parsed.netloc}{parsed.path}"