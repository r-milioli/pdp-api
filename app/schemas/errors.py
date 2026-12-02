from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ErrorCode = Literal[
    "invalid_request",
    "unauthorized",
    "host_not_allowed",
    "captcha",
    "blocked",
    "profile_busy",
    "timeout",
    "navigation_failed",
    "html_too_large",
    "profile_open_failed",
    "ixbrowser_unavailable",
    "internal_error",
]

ERROR_HTTP_STATUS: dict[str, int] = {
    "invalid_request": 400,
    "unauthorized": 401,
    "host_not_allowed": 403,
    "captcha": 422,
    "blocked": 422,
    "profile_busy": 429,
    "timeout": 504,
    "navigation_failed": 502,
    "html_too_large": 502,
    "profile_open_failed": 502,
    "ixbrowser_unavailable": 503,
    "internal_error": 500,
}

RETRYABLE: dict[str, bool] = {
    "invalid_request": False,
    "unauthorized": False,
    "host_not_allowed": False,
    "captcha": False,
    "blocked": False,
    "profile_busy": True,
    "timeout": True,
    "navigation_failed": True,
    "html_too_large": False,
    "profile_open_failed": True,
    "ixbrowser_unavailable": True,
    "internal_error": True,
}


class ErrorDetail(BaseModel):
    code: ErrorCode
    message: str
    retryable: bool


class ErrorBody(BaseModel):
    ok: Literal[False] = False
    request_id: str
    profile_id: int | None = None
    error: ErrorDetail
    final_url: str | None = None
    http_status: int | None = None
    title: str | None = None
    diagnostics: dict[str, Any] = Field(default_factory=dict)
    screenshot_b64: str | None = None
    elapsed_ms: int | None = None


class BridgeError(Exception):
    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        profile_id: int | None = None,
        final_url: str | None = None,
        http_status: int | None = None,
        title: str | None = None,
        diagnostics: dict[str, Any] | None = None,
        screenshot_b64: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.profile_id = profile_id
        self.final_url = final_url
        self.http_status = http_status
        self.title = title
        self.diagnostics = diagnostics or {}
        self.screenshot_b64 = screenshot_b64

    def to_body(self, request_id: str, elapsed_ms: int | None = None) -> ErrorBody:
        return ErrorBody(
            request_id=request_id,
            profile_id=self.profile_id,
            error=ErrorDetail(
                code=self.code,
                message=self.message,
                retryable=RETRYABLE.get(self.code, True),
            ),
            final_url=self.final_url,
            http_status=self.http_status,
            title=self.title,
            diagnostics=self.diagnostics,
            screenshot_b64=self.screenshot_b64,
            elapsed_ms=elapsed_ms,
        )

    @property
    def http_code(self) -> int:
        return ERROR_HTTP_STATUS.get(self.code, 500)