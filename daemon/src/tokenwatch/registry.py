"""Provider registry: instantiates enabled providers from Config and manages lifecycle."""
from __future__ import annotations

import logging

from tokenwatch.config import Config
from tokenwatch.providers.base import UsageProvider
from tokenwatch.providers.claude_code import ClaudeCodeProvider, ClaudeCodeSettings
from tokenwatch.storage import UsageStore

logger = logging.getLogger(__name__)


class ProviderRegistry:
    def __init__(self, config: Config) -> None:
        self._config = config
        self._providers: dict[str, UsageProvider] = {}
        self._store: UsageStore | None = None

    def build(self) -> None:
        if self._config.storage.enabled:
            try:
                self._store = UsageStore(self._config.storage.db_path)
                logger.info("storage: writing to %s", self._config.storage.db_path)
            except Exception:
                logger.exception("storage init failed; continuing without persistence")
                self._store = None
        if self._config.providers.claude_code.enabled:
            cc = self._config.providers.claude_code
            provider = ClaudeCodeProvider(
                settings=ClaudeCodeSettings(
                    claude_dir=cc.claude_dir,
                    plan_tier_override_tokens=cc.plan_tier_override_tokens,
                    enable_cli_probe=cc.enable_cli_probe,
                    cli_probe_ttl_sec=cc.cli_probe_ttl_sec,
                ),
                store=self._store,
            )
            self._providers[provider.provider_id] = provider
        # Future: discover via importlib.metadata.entry_points(group="tokenwatch.providers")
        # and instantiate; v1 ships only the built-in.

    async def start_all(self) -> None:
        for p in self._providers.values():
            await p.start()

    async def stop_all(self) -> None:
        for p in self._providers.values():
            try:
                await p.stop()
            except Exception:
                logger.exception("provider %s stop failed", p.provider_id)
        if self._store is not None:
            try:
                self._store.close()
            except Exception:
                logger.exception("storage close failed")

    def get(self, provider_id: str) -> UsageProvider | None:
        return self._providers.get(provider_id)

    def all(self) -> list[UsageProvider]:
        return list(self._providers.values())
