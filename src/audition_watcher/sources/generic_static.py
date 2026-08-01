"""Static HTML source adapter using httpx + Beautiful Soup."""

from __future__ import annotations

from pathlib import Path

import httpx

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


class StaticHtmlSource:
    def __init__(self, config: SourceConfig, *, project_root: Path) -> None:
        self.config = config
        self.project_root = project_root
        self.source_id = config.id

    async def collect(self, context: ScanContext) -> list[AuditionListing]:
        html: str | None = None
        if context.use_fixtures:
            html = read_fixture(self.project_root, self.config.fixture_path)
        if html is None:
            async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:
                response = await client.get(str(self.config.start_urls[0]))
                response.raise_for_status()
                html = response.text

        soup = soup_from_html(html)
        selectors = self.config.selectors
        listing_sel = selectors.listing or ".audition"
        cards = soup.select(listing_sel)
        listings: list[AuditionListing] = []
        base_url = str(self.config.start_urls[0])

        for card in cards:
            title_node = card.select_one(selectors.title) if selectors.title else None
            title = text_or_none(title_node) or text_or_none(card.select_one("h2, h3, .title"))
            if not title:
                continue
            link = card.select_one(selectors.url) if selectors.url else card.select_one("a")
            href = abs_url(base_url, attr_str(link, "href")) or base_url
            deadline = None
            if selectors.deadline:
                deadline = text_or_none(card.select_one(selectors.deadline))
            location = (
                text_or_none(card.select_one(selectors.location)) if selectors.location else None
            )
            compensation = (
                text_or_none(card.select_one(selectors.compensation))
                if selectors.compensation
                else None
            )
            project_type = (
                text_or_none(card.select_one(selectors.project_type))
                if selectors.project_type
                else None
            )
            description = (
                text_or_none(card.select_one(selectors.description))
                if selectors.description
                else text_or_none(card)
            )
            role_blocks = card.select(selectors.role) if selectors.role else []
            roles = parse_roles_from_blocks(role_blocks) if role_blocks else None
            listings.append(
                listing_from_card(
                    source=self.config,
                    title=title,
                    url=href,
                    deadline_text=deadline,
                    location=location,
                    compensation=compensation,
                    project_type=project_type,
                    description=description,
                    roles=roles,
                )
            )
            if context.limit and len(listings) >= context.limit:
                break
        return listings
