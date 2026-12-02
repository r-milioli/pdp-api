from __future__ import annotations

import re
from dataclasses import dataclass

from app.config import CaptchaConfig


@dataclass
class DetectionResult:
    captcha_detected: bool = False
    blocked: bool = False
    reason: str | None = None


def detect_page_issues(
    *,
    url: str,
    title: str | None,
    http_status: int | None,
    captcha_hit: bool,
    config: CaptchaConfig,
) -> DetectionResult:
    if http_status in (403, 429):
        return DetectionResult(blocked=True, reason=f"http_status={http_status}")

    for pattern in config.url_patterns:
        if re.search(pattern, url or ""):
            return DetectionResult(captcha_detected=True, reason=f"url_pattern={pattern}")

    for pattern in config.title_patterns:
        if re.search(pattern, title or ""):
            return DetectionResult(captcha_detected=True, reason=f"title_pattern={pattern}")

    if captcha_hit:
        return DetectionResult(captcha_detected=True, reason="selector_match")

    return DetectionResult()


async def page_has_captcha_selectors(page, selectors: list[str]) -> bool:
    for selector in selectors:
        try:
            loc = page.locator(selector)
            if await loc.count() > 0:
                return True
        except Exception:
            continue
    return False