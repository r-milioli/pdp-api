from __future__ import annotations

import logging
from typing import Any

import httpx

from app.schemas.errors import BridgeError

logger = logging.getLogger(__name__)


class IxBrowserClient:
    """Cliente HTTP da Local API v2 do ixBrowser (`/api/v2`)."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 53200,
        timeout_s: float = 60.0,
    ) -> None:
        self.host = host
        self.port = port
        self.base_url = f"http://{host}:{port}/api/v2"
        self.timeout_s = timeout_s

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(self.timeout_s, connect=3.0),
        )

    async def ping(self) -> bool:
        try:
            async with self._client() as client:
                resp = await client.post("/profile-list", json={"page": 1, "limit": 1})
                return resp.status_code < 500
        except (httpx.HTTPError, OSError):
            return False

    async def _request(self, path: str, payload: dict[str, Any] | None = None) -> Any:
        try:
            async with self._client() as client:
                resp = await client.post(path, json=payload or {})
        except (httpx.HTTPError, OSError) as exc:
            raise BridgeError(
                "ixbrowser_unavailable",
                f"Local API inacessível em {self.host}:{self.port}",
            ) from exc

        try:
            data = resp.json()
        except ValueError as exc:
            raise BridgeError(
                "ixbrowser_unavailable",
                f"Resposta inválida da Local API (HTTP {resp.status_code})",
            ) from exc

        if resp.status_code >= 500:
            raise BridgeError(
                "ixbrowser_unavailable",
                f"Local API HTTP {resp.status_code}",
            )

        if not isinstance(data, dict):
            return data

        error = data.get("error")
        if isinstance(error, dict):
            code = error.get("code", 0)
            try:
                code_int = int(code)
            except (TypeError, ValueError):
                code_int = -1
            if code_int != 0:
                message = str(error.get("message") or f"Local API error code={code_int}")
                raise BridgeError("profile_open_failed", message)

        return data.get("data", data)

    async def open_profile(
        self,
        profile_id: int,
        *,
        load_extensions: bool = True,
        load_profile_info_page: bool = False,
        cookies_backup: bool = False,
    ) -> dict[str, Any]:
        payload = {
            "profile_id": profile_id,
            "load_extensions": load_extensions,
            "load_profile_info_page": load_profile_info_page,
            "cookies_backup": cookies_backup,
        }

        last_error: BridgeError | None = None
        data: Any = None
        for path in ("/profile-open", "/profile/open"):
            try:
                data = await self._request(path, payload)
                break
            except BridgeError as exc:
                last_error = exc
                if exc.code == "ixbrowser_unavailable":
                    raise
                continue
        else:
            assert last_error is not None
            raise last_error

        if not isinstance(data, dict):
            raise BridgeError(
                "profile_open_failed",
                "Resposta de abertura de perfil inesperada",
                profile_id=profile_id,
            )

        debugging = (
            data.get("debugging_address")
            or data.get("debugger_address")
            or data.get("ws")
            or data.get("selenium_address")
        )
        if not debugging:
            raise BridgeError(
                "profile_open_failed",
                "Local API não retornou debugging_address para o perfil",
                profile_id=profile_id,
            )

        return {
            "debugging_address": str(debugging),
            "webdriver": data.get("webdriver"),
            "raw": data,
        }

    async def close_profile(self, profile_id: int) -> None:
        for path in ("/profile-close", "/profile/close"):
            try:
                await self._request(path, {"profile_id": profile_id})
                return
            except BridgeError as exc:
                if exc.code == "ixbrowser_unavailable":
                    logger.warning(
                        "Falha ao fechar perfil %s: Local API indisponível", profile_id
                    )
                    return
                continue
        logger.warning("Falha ao fechar perfil %s", profile_id)

    async def get_opened_profiles(self) -> list[int]:
        data: Any = None
        for path in ("/profile-opened-list", "/profile/opened"):
            try:
                data = await self._request(path, {})
                break
            except BridgeError:
                continue
        if data is None:
            return []

        items: list[Any]
        if isinstance(data, list):
            items = data
        elif isinstance(data, dict):
            raw = data.get("list") or data.get("profiles") or data.get("data")
            items = raw if isinstance(raw, list) else []
        else:
            items = []

        result: list[int] = []
        for item in items:
            if isinstance(item, int):
                result.append(item)
            elif isinstance(item, dict) and "profile_id" in item:
                result.append(int(item["profile_id"]))
        return result
