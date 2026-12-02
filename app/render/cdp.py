from __future__ import annotations

import asyncio
import base64
import logging
from dataclasses import dataclass

from playwright.async_api import Browser, Page, Playwright, async_playwright

from app.config import AppConfig
from app.render.detect import detect_page_issues, page_has_captcha_selectors
from app.schemas.errors import BridgeError

logger = logging.getLogger(__name__)


@dataclass
class NavigateResult:
    final_url: str
    http_status: int | None
    title: str | None
    html: str
    screenshot_b64: str | None
    captcha_detected: bool
    blocked: bool


class CdpSession:
    def __init__(self, debugging_address: str, config: AppConfig) -> None:
        self.debugging_address = debugging_address
        self.config = config
        self._pw: Playwright | None = None
        self._browser: Browser | None = None

    async def __aenter__(self) -> CdpSession:
        endpoint = self.debugging_address
        if not endpoint.startswith("http://") and not endpoint.startswith("ws://"):
            endpoint = f"http://{endpoint}"
        self._pw = await async_playwright().start()
        try:
            self._browser = await self._pw.chromium.connect_over_cdp(endpoint)
        except Exception as exc:
            await self._pw.stop()
            self._pw = None
            raise BridgeError(
                "navigation_failed",
                f"Falha ao conectar via CDP em {endpoint}",
            ) from exc
        return self

    async def __aexit__(self, *args) -> None:
        # Não fecha o browser remoto — só desconecta o Playwright
        if self._browser:
            try:
                await self._browser.close()
            except Exception:
                logger.debug("Erro ao desconectar browser CDP", exc_info=True)
            self._browser = None
        if self._pw:
            await self._pw.stop()
            self._pw = None

    def _page(self) -> Page:
        assert self._browser is not None
        if self._browser.contexts:
            ctx = self._browser.contexts[0]
            if ctx.pages:
                return ctx.pages[0]
            # create_page é sync no API sync; async:
            raise BridgeError("navigation_failed", "Contexto CDP sem páginas")
        raise BridgeError("navigation_failed", "Nenhum contexto CDP disponível")

    async def _ensure_page(self) -> Page:
        assert self._browser is not None
        if not self._browser.contexts:
            raise BridgeError("navigation_failed", "Nenhum contexto CDP disponível")
        ctx = self._browser.contexts[0]
        if ctx.pages:
            return ctx.pages[0]
        return await ctx.new_page()

    async def navigate(
        self,
        url: str,
        *,
        timeout_ms: int,
        wait_until: str,
        wait_ms_after_load: int,
        want_screenshot: bool,
        capture_on_error: bool = True,
    ) -> NavigateResult:
        page = await self._ensure_page()
        http_status: int | None = None

        def _on_response(response) -> None:
            nonlocal http_status
            try:
                if response.url.rstrip("/") == url.rstrip("/") or response.request.is_navigation_request():
                    if response.request.resource_type == "document":
                        http_status = response.status
            except Exception:
                pass

        page.on("response", _on_response)

        try:
            response = await page.goto(
                url,
                timeout=timeout_ms,
                wait_until=wait_until,  # type: ignore[arg-type]
            )
            if response is not None and http_status is None:
                http_status = response.status
        except Exception as exc:
            screenshot = None
            title = None
            final_url = url
            try:
                final_url = page.url
                title = await page.title()
                if capture_on_error:
                    screenshot = await self._screenshot(page)
            except Exception:
                pass
            msg = str(exc)
            code = "timeout" if "Timeout" in msg or "timeout" in msg.lower() else "navigation_failed"
            raise BridgeError(
                code,  # type: ignore[arg-type]
                f"Falha na navegação: {msg}",
                final_url=final_url,
                title=title,
                http_status=http_status,
                screenshot_b64=screenshot,
            ) from exc

        if wait_ms_after_load > 0:
            await asyncio.sleep(wait_ms_after_load / 1000.0)

        final_url = page.url
        title = await page.title()
        captcha_hit = await page_has_captcha_selectors(page, self.config.captcha.selectors)
        detection = detect_page_issues(
            url=final_url,
            title=title,
            http_status=http_status,
            captcha_hit=captcha_hit,
            config=self.config.captcha,
        )

        screenshot_b64 = None
        if detection.captcha_detected or detection.blocked:
            if capture_on_error:
                screenshot_b64 = await self._screenshot(page)
            html = ""
            return NavigateResult(
                final_url=final_url,
                http_status=http_status,
                title=title,
                html=html,
                screenshot_b64=screenshot_b64,
                captcha_detected=detection.captcha_detected,
                blocked=detection.blocked,
            )

        html = await page.content()
        if len(html.encode("utf-8")) > self.config.max_html_bytes:
            raise BridgeError(
                "html_too_large",
                f"HTML acima de max_html_bytes ({self.config.max_html_bytes})",
                final_url=final_url,
                title=title,
                http_status=http_status,
            )

        if want_screenshot:
            screenshot_b64 = await self._screenshot(page)

        return NavigateResult(
            final_url=final_url,
            http_status=http_status,
            title=title,
            html=html,
            screenshot_b64=screenshot_b64,
            captcha_detected=False,
            blocked=False,
        )

    async def _screenshot(self, page: Page) -> str | None:
        try:
            raw = await page.screenshot(
                type="jpeg",
                quality=self.config.screenshot_quality,
                full_page=False,
            )
            return base64.b64encode(raw).decode("ascii")
        except Exception:
            logger.warning("Falha ao capturar screenshot", exc_info=True)
            return None