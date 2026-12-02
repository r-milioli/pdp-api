from __future__ import annotations

from app.config import AppConfig, CaptchaConfig
from app.render.detect import detect_page_issues
from app.schemas.errors import BridgeError, ERROR_HTTP_STATUS


def test_error_http_mapping():
    assert ERROR_HTTP_STATUS["captcha"] == 422
    assert ERROR_HTTP_STATUS["blocked"] == 422
    assert ERROR_HTTP_STATUS["profile_busy"] == 429
    assert ERROR_HTTP_STATUS["ixbrowser_unavailable"] == 503
    assert ERROR_HTTP_STATUS["timeout"] == 504


def test_bridge_error_body():
    err = BridgeError(
        "captcha",
        "Página de verificação/captcha detectada",
        profile_id=1,
        diagnostics={"captcha_detected": True, "blocked": False},
        screenshot_b64="abc",
    )
    body = err.to_body("req1", elapsed_ms=100)
    assert body.ok is False
    assert body.error.retryable is False
    assert body.screenshot_b64 == "abc"
    assert err.http_code == 422


def test_title_pattern_detection():
    cfg = CaptchaConfig(title_patterns=[r"(?i)are you a human"], url_patterns=[], selectors=[])
    r = detect_page_issues(
        url="https://shop.example/p",
        title="Are you a human?",
        http_status=200,
        captcha_hit=False,
        config=cfg,
    )
    assert r.captcha_detected is True


def test_default_config_totals():
    cfg = AppConfig()
    assert cfg.total_timeout_ms <= 100_000
    assert cfg.max_concurrent_profiles == 2
    assert cfg.max_html_bytes == 5_000_000
