from __future__ import annotations

import hmac

from fastapi import Header, Request

from app.config import get_settings
from app.schemas.errors import BridgeError


def constant_time_api_key_match(provided: str | None, expected: str) -> bool:
    if provided is None:
        return False
    a = provided.encode("utf-8")
    b = expected.encode("utf-8")
    if len(a) != len(b):
        hmac.compare_digest(b, b)
        return False
    return hmac.compare_digest(a, b)


async def require_api_key(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="x-api-key"),
) -> None:
    expected = get_settings().bridge_api_key
    if not constant_time_api_key_match(x_api_key, expected):
        raise BridgeError("unauthorized", "x-api-key ausente ou inválida")
    request.state.api_key_ok = True
