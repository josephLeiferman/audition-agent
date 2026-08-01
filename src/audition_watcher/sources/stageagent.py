"""StageAgent opportunities source."""

from __future__ import annotations

from pathlib import Path

from audition_watcher.schemas import AuditionListing, RoleData, ScanContext, SourceConfig
from audition_watcher.sources.base import (
    abs_url,
    attr_str,
    extract_age_range,
    extract_ethnicity,
    extract_gender,
    fetch_html_httpx,
    fetch_html_playwright,
    listing_from_card,
    read_fixture,
    soup_from_html,
    text_or_none,
)


class StageAgentSource:
    def __init__(self, config: SourceConfig, *, project_root: Path) -> None:
        self.config = config
        self.project_root = project_root
        self.source_id = config.id

    async def collect(self, context: ScanContext) -> list[AuditionListing]:
        html = None
        if context.use_fixtures:
            html = read_fixture(self.project_root, self.config.fixture_path)
        if html is None:
            url = str(self.config.start_urls[0])
            try:
                html = await fetch_html_httpx(url)
            except Exception:
                html = await fetch_html_playwright(
                    self.config, url, headed=context.headed
                )
            if "security verification" in html.lower() or "cf-browser-verification" in html.lower():
                msg = (
                    "StageAgent is behind Cloudflare bot protection; "
                    "automated extraction is blocked without bypassing CAPTCHA"
                )
                raise RuntimeError(msg)

        soup = soup_from_html(html)
        base = str(self.config.start_urls[0])
        listings: list[AuditionListing] = []

        cards = soup.select(
            ".casting-call, .audition, article, .call, .listing, "
            "a[href*='/opportunities/']"
        )
        seen: set[str] = set()
        for card in cards:
            link = card if card.name == "a" else card.select_one("a[href*='/opportunities/'], a")
            title = text_or_none(card.select_one("h2, h3, .title")) or text_or_none(link)
            if not title:
                continue
            href = abs_url(base, attr_str(link, "href")) or base
            if href in seen:
                continue
            seen.add(href)
            blob = text_or_none(card) or title
            # Prefer LA-relevant cards when a location signal is present
            lowered = blob.lower()
            if any(
                city in lowered
                for city in ("new york", "chicago", "nyc", "broadway")
            ) and "los angeles" not in lowered:
                continue
            if (
                "location" in lowered
                and "los angeles" not in lowered
                and "ca" not in lowered
                and "california" not in lowered
            ):
                continue
            age_min, age_max = extract_age_range(blob)
            listings.append(
                listing_from_card(
                    source=self.config,
                    title=title,
                    url=href,
                    location="Los Angeles, CA"
                    if "los angeles" in lowered
                    else text_or_none(card.select_one(".location")),
                    compensation=text_or_none(card.select_one(".pay, .compensation")),
                    project_type="theatre",
                    description=blob,
                    roles=[
                        RoleData(
                            role_name="Performer",
                            role_type="principal",
                            description=blob,
                            playing_age_minimum=age_min,
                            playing_age_maximum=age_max,
                            gender_requirement=extract_gender(blob),
                            ethnicity_requirement=extract_ethnicity(blob),
                        )
                    ],
                )
            )
            if context.limit and len(listings) >= context.limit:
                break
        return listings
