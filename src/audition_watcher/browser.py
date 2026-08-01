"""Shared Playwright browser management."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from audition_watcher.schemas import SourceConfig


class BrowserManager:
    """Launch and manage Chromium contexts with rate limits and domain guards."""

    def __init__(self, *, headed: bool = False) -> None:
        self.headed = headed
        self._playwright: Any | None = None
        self._browser: Any | None = None

    async def start(self) -> None:
        from playwright.async_api import async_playwright

        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(headless=not self.headed)

    async def stop(self) -> None:
        if self._browser is not None:
            await self._browser.close()
            self._browser = None
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None

    @asynccontextmanager
    async def source_context(self, source: SourceConfig) -> AsyncIterator[Any]:
        if self._browser is None:
            await self.start()
        assert self._browser is not None
        context = await self._browser.new_context()
        await context.route("**/*", self._make_route_handler(source))
        page = await context.new_page()
        page.set_default_navigation_timeout(45_000)
        page.set_default_timeout(30_000)
        try:
            yield page
        finally:
            await context.close()

    def _make_route_handler(self, source: SourceConfig):
        allowed = {d.lower() for d in source.allowed_domains}

        async def handler(route: Any) -> None:
            request = route.request
            resource_type = request.resource_type
            if resource_type in {"image", "media", "font"}:
                await route.abort()
                return
            url = request.url.lower()
            if any(
                marker in url
                for marker in (
                    "google-analytics",
                    "googletagmanager",
                    "facebook.net",
                    "doubleclick",
                    "hotjar",
                    "segment.io",
                )
            ):
                await route.abort()
                return
            host = (urlparse(request.url).hostname or "").lower()
            host_blocked = host and not any(host == d or host.endswith(f".{d}") for d in allowed)
            if host_blocked and resource_type in {"document", "xhr", "fetch"}:
                await route.abort()
                return
            await route.continue_()

        return handler

    async def rate_limit(self, source: SourceConfig) -> None:
        delay = 1.0 / source.requests_per_second if source.requests_per_second > 0 else 0
        if delay > 0:
            await asyncio.sleep(delay)

    async def save_failure_artifacts(
        self,
        page: Any,
        artifacts_dir: Path,
        source_id: str,
        scan_run_id: str,
    ) -> Path:
        target = artifacts_dir / scan_run_id / source_id
        target.mkdir(parents=True, exist_ok=True)
        screenshot_path = target / "failure.png"
        html_path = target / "failure.html"
        try:
            await page.screenshot(path=str(screenshot_path), full_page=True)
        except Exception:
            screenshot_path.write_bytes(b"")
        try:
            html_path.write_text(await page.content(), encoding="utf-8")
        except Exception as exc:
            html_path.write_text(f"<!-- failed to capture html: {exc} -->", encoding="utf-8")
        return target
