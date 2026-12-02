from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

# Garante chave previsível antes de importar o app
os.environ["BRIDGE_API_KEY"] = "test-secret-key-32chars-minimum!"
os.environ["BRIDGE_CONFIG"] = "config.example.yaml"

from app.config import clear_config_caches
from app.main import app
from app.schemas.render import RenderRequest
from app.security.api_key import constant_time_api_key_match


@pytest.fixture(autouse=True)
def _reset_settings():
    clear_config_caches()
    os.environ["BRIDGE_API_KEY"] = "test-secret-key-32chars-minimum!"
    yield
    clear_config_caches()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


AUTH = {"x-api-key": "test-secret-key-32chars-minimum!"}


def test_api_key_constant_time():
    assert constant_time_api_key_match("abc", "abc")
    assert not constant_time_api_key_match("abc", "abd")
    assert not constant_time_api_key_match(None, "abc")
    assert not constant_time_api_key_match("ab", "abc")


def test_reject_non_http_url():
    with pytest.raises(ValidationError):
        RenderRequest(
            url="file:///etc/passwd",
            ixbrowser={"profile_id": 1},
        )


def test_reject_actions_v1():
    with pytest.raises(ValidationError):
        RenderRequest(
            url="https://example.com/p",
            ixbrowser={"profile_id": 1},
            actions=[{"type": "scroll"}],
        )


def test_unauthorized(client: TestClient):
    resp = client.post(
        "/v1/render",
        json={"url": "https://example.com/p", "ixbrowser": {"profile_id": 1}},
    )
    assert resp.status_code == 401
    body = resp.json()
    assert body["ok"] is False
    assert body["error"]["code"] == "unauthorized"


def test_host_not_allowed(client: TestClient):
    resp = client.post(
        "/v1/render",
        headers=AUTH,
        json={
            "url": "https://example.com/p",
            "ixbrowser": {"profile_id": 1, "host": "192.168.0.10"},
        },
    )
    assert resp.status_code == 403
    body = resp.json()
    assert body["error"]["code"] == "host_not_allowed"


def test_invalid_url_scheme_via_api(client: TestClient):
    resp = client.post(
        "/v1/render",
        headers=AUTH,
        json={"url": "chrome://version", "ixbrowser": {"profile_id": 1}},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_request"


def test_health_requires_auth(client: TestClient):
    resp = client.get("/v1/health")
    assert resp.status_code == 401


def test_health_degraded_without_ixbrowser(client: TestClient):
    resp = client.get("/v1/health", headers=AUTH)
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] in ("ok", "degraded")
    assert "ixbrowser_reachable" in body
    assert "open_profiles" in body
    # Sem ixBrowser local, espera-se degraded
    if not body["ixbrowser_reachable"]:
        assert body["status"] == "degraded"


def test_render_ixbrowser_unavailable(client: TestClient):
    resp = client.post(
        "/v1/render",
        headers=AUTH,
        json={"url": "https://example.com/p", "ixbrowser": {"profile_id": 1}},
    )
    # Sem Local API: 503 tipado (ou profile_open_failed se a API responder mal)
    assert resp.status_code in (502, 503)
    body = resp.json()
    assert body["ok"] is False
    assert body["error"]["code"] in ("ixbrowser_unavailable", "profile_open_failed")
    assert body["error"]["retryable"] is True


def test_detect_captcha_patterns():
    from app.config import CaptchaConfig
    from app.render.detect import detect_page_issues

    cfg = CaptchaConfig(
        url_patterns=[r"(?i)captcha"],
        title_patterns=[r"(?i)robot"],
        selectors=[],
    )
    r = detect_page_issues(
        url="https://x.com/captcha",
        title="ok",
        http_status=200,
        captcha_hit=False,
        config=cfg,
    )
    assert r.captcha_detected

    r2 = detect_page_issues(
        url="https://x.com/p",
        title="Hi",
        http_status=403,
        captcha_hit=False,
        config=cfg,
    )
    assert r2.blocked
