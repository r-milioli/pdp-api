from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field

from app.config import AppConfig
from app.ixbrowser.client import IxBrowserClient
from app.schemas.errors import BridgeError
from app.schemas.render import IxBrowserOptions

logger = logging.getLogger(__name__)


@dataclass
class OpenProfile:
    profile_id: int
    debugging_address: str
    host: str
    port: int
    opened_by_us: bool
    last_used_monotonic: float = field(default_factory=time.monotonic)


class ProfileManager:
    def __init__(self, config: AppConfig) -> None:
        self._config = config
        self._profiles: dict[int, OpenProfile] = {}
        self._locks: dict[int, asyncio.Lock] = {}
        self._locks_guard = asyncio.Lock()
        self._global_sem = asyncio.Semaphore(config.max_concurrent_profiles)
        self._idle_task: asyncio.Task[None] | None = None
        self._stopping = False

    async def start(self) -> None:
        self._stopping = False
        self._idle_task = asyncio.create_task(self._idle_loop(), name="idle-close")

    async def stop(self) -> None:
        self._stopping = True
        if self._idle_task:
            self._idle_task.cancel()
            try:
                await self._idle_task
            except asyncio.CancelledError:
                pass
            self._idle_task = None
        await self.close_all_owned()

    def open_profile_ids(self) -> list[int]:
        return sorted(self._profiles.keys())

    async def _get_lock(self, profile_id: int) -> asyncio.Lock:
        async with self._locks_guard:
            if profile_id not in self._locks:
                self._locks[profile_id] = asyncio.Lock()
            return self._locks[profile_id]

    async def acquire_and_open(self, options: IxBrowserOptions) -> OpenProfile:
        lock = await self._get_lock(options.profile_id)
        queue_wait_s = self._config.queue_wait_ms / 1000.0

        try:
            await asyncio.wait_for(lock.acquire(), timeout=queue_wait_s)
        except asyncio.TimeoutError as exc:
            raise BridgeError(
                "profile_busy",
                f"Perfil {options.profile_id} ocupado além de queue_wait_ms",
                profile_id=options.profile_id,
            ) from exc

        acquired_global = False
        try:
            try:
                await asyncio.wait_for(self._global_sem.acquire(), timeout=queue_wait_s)
                acquired_global = True
            except asyncio.TimeoutError as exc:
                raise BridgeError(
                    "profile_busy",
                    "Limite de perfis concorrentes atingido",
                    profile_id=options.profile_id,
                ) from exc

            profile = await self._ensure_open(options)
            profile.last_used_monotonic = time.monotonic()
            # Mantém o lock do perfil até release; libera o semáforo global
            # apenas no release para contar jobs ativos por perfil, não só
            # perfis abertos. O semáforo limita jobs paralelos entre perfis.
            return profile
        except Exception:
            if acquired_global:
                self._global_sem.release()
            lock.release()
            raise

    async def release(self, profile_id: int) -> None:
        if profile_id in self._profiles:
            self._profiles[profile_id].last_used_monotonic = time.monotonic()
        lock = await self._get_lock(profile_id)
        if lock.locked():
            lock.release()
        self._global_sem.release()

    async def _ensure_open(self, options: IxBrowserOptions) -> OpenProfile:
        existing = self._profiles.get(options.profile_id)
        if existing and existing.host == options.host and existing.port == options.port:
            return existing

        client = IxBrowserClient(host=options.host, port=options.port)
        # open_profile: se o perfil já estiver aberto, vários builds ainda
        # devolvem debugging_address; se não, falha com profile_open_failed.
        opened = await client.open_profile(
            options.profile_id,
            load_extensions=options.load_extensions,
            load_profile_info_page=options.load_profile_info_page,
        )
        opened_by_us = True

        state = OpenProfile(
            profile_id=options.profile_id,
            debugging_address=opened["debugging_address"],
            host=options.host,
            port=options.port,
            opened_by_us=opened_by_us,
        )
        self._profiles[options.profile_id] = state
        logger.info(
            "Perfil %s pronto em %s (opened_by_us=%s)",
            options.profile_id,
            state.debugging_address,
            opened_by_us,
        )
        return state

    async def close_profile(self, profile_id: int) -> None:
        state = self._profiles.pop(profile_id, None)
        if not state:
            return
        if not state.opened_by_us:
            logger.info("Perfil %s não foi aberto pela Bridge; não fecha", profile_id)
            return
        client = IxBrowserClient(host=state.host, port=state.port)
        await client.close_profile(profile_id)
        logger.info("Perfil %s fechado por idle/shutdown", profile_id)

    async def close_all_owned(self) -> None:
        for profile_id in list(self._profiles.keys()):
            await self.close_profile(profile_id)

    async def _idle_loop(self) -> None:
        idle_s = max(60.0, self._config.idle_close_minutes * 60.0)
        while not self._stopping:
            await asyncio.sleep(30.0)
            now = time.monotonic()
            to_close: list[int] = []
            for pid, state in list(self._profiles.items()):
                lock = await self._get_lock(pid)
                if lock.locked():
                    continue
                if now - state.last_used_monotonic >= idle_s:
                    to_close.append(pid)
            for pid in to_close:
                try:
                    await self.close_profile(pid)
                except Exception:
                    logger.exception("Erro ao fechar perfil idle %s", pid)