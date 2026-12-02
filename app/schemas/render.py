from __future__ import annotations

from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator, model_validator


class IxBrowserOptions(BaseModel):
    profile_id: int
    host: str = "127.0.0.1"
    port: int = 53200
    load_extensions: bool = True
    load_profile_info_page: bool = False
    wait_ms_after_load: int = Field(default=4000, ge=0, le=120_000)


class RenderRequest(BaseModel):
    url: str
    ixbrowser: IxBrowserOptions
    timeout_ms: int = Field(default=45000, ge=1000, le=120_000)
    wait_until: Literal["load", "domcontentloaded", "networkidle"] = "domcontentloaded"
    screenshot: bool = False
    actions: list[Any] | None = None

    @field_validator("url")
    @classmethod
    def validate_url_scheme(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https"):
            raise ValueError("url deve usar esquema http ou https")
        if not parsed.netloc:
            raise ValueError("url inválida")
        return value

    @model_validator(mode="after")
    def reject_actions_v1(self) -> RenderRequest:
        if self.actions is not None:
            raise ValueError("campo actions é reservado para v2")
        return self


class Diagnostics(BaseModel):
    captcha_detected: bool = False
    blocked: bool = False


class RenderResponse(BaseModel):
    ok: Literal[True] = True
    request_id: str
    profile_id: int
    final_url: str
    http_status: int | None = None
    title: str | None = None
    html: str
    screenshot_b64: str | None = None
    diagnostics: Diagnostics
    elapsed_ms: int