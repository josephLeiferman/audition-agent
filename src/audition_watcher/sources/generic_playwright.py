"""Playwright-based HTML source adapter."""

from __future__ import annotations

from pathlib import Path

from audition_watcher.browser import BrowserManager
from audition_watcher.schemas import AuditionListing, ScanContext, SourceConfig
from audition_watcher.sources.base import (
    abs_url,
    attr_str,
    listing_from_card,
    parse_roles_from_blocks,
    read_fixture,
    soup_from_html,
    text_or_none,
)


class PlaywrightHtmlSource:
    def __init__(self, config: SourceConfig, *, project_root: Path) -> None:
        self.config = config
        self.project_root = project_root
        self.source_id = config.id

    async def collect(self, context: ScanContext) -> list[AuditionListing]:
        if context.use_fixtures:
            html = read_fixture(self.project_root, self.config.fixture_path)
            if html is not None:
                return self._parse_html(html, str(self.config.start_urls[0]), context)

        manager = BrowserManager(headed=context.headed)
        await manager.start()
        try:
            async with manager.source_context(self.config) as page:
                await page.goto(str(self.config.start_urls[0]), wait_until="domcontentloaded")
                await manager.rate_limit(self.config)
                html = await page.content()
                return self._parse_html(html, str(self.config.start_urls[0]), context)
        finally:
            await manager.stop()

    def _parse_html(self, html: str, base_url: str, context: ScanContext) -> list[AuditionListing]:
        soup = soup_from_html(html)
        selectors = self.config.selectors
        listing_sel = selectors.listing or ".audition"
        listings: list[AuditionListing] = []
        for card in soup.select(listing_sel):
            title_node = card.select_one(selectors.title) if selectors.title else None
            title = text_or_none(title_node) or text_or_none(card.select_one("h2, h3, a"))
            if not title:
                continue
            link = card.select_one(selectors.url) if selectors.url else card.select_one("a")
            href = abs_url(base_url, attr_str(link, "href")) or base_url
            deadline = (
                text_or_none(card.select_one(selectors.deadline)) if selectors.deadline else None
            )
            role_blocks = card.select(selectors.role) if selectors.role else []
            listings.append(
                listing_from_card(
                    source=self.config,
                    title=title,
                    url=href,
                    deadline_text=deadline,
                    location=(
                        text_or_none(card.select_one(selectors.location))
                        if selectors.location
                        else None
                    ),
                    compensation=(
                        text_or_none(card.select_one(selectors.compensation))
                        if selectors.compensation
                        else None
                    ),
                    project_type=(
                        text_or_none(card.select_one(selectors.project_type))
                        if selectors.project_type
                        else None
                    ),
                    description=text_or_none(card),
                    roles=parse_roles_from_blocks(role_blocks) if role_blocks else None,
                )
            )
            if context.limit and len(listings) >= context.limit:
                break
        return listings
