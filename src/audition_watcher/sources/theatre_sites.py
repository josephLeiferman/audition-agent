"""Theatre company casting page sources."""

from __future__ import annotations

from pathlib import Path

from audition_watcher.schemas import AuditionListing, RoleData, ScanContext, SourceConfig
from audition_watcher.sources.base import (
    abs_url,
    attr_str,
    extract_age_range,
    extract_ethnicity,
    extract_gender,
    listing_from_card,
    read_fixture,
    soup_from_html,
    text_or_none,
)


class _TheatrePageSource:
    default_project_type = "theatre"
    default_role_type = "principal"

    def __init__(self, config: SourceConfig, *, project_root: Path) -> None:
        self.config = config
        self.project_root = project_root
        self.source_id = config.id

    async def _load_html(self, context: ScanContext) -> str:
        html = None
        if context.use_fixtures:
            html = read_fixture(self.project_root, self.config.fixture_path)
        if html is None:
            import httpx

            async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:
                response = await client.get(str(self.config.start_urls[0]))
                response.raise_for_status()
                html = response.text
        return html

    def _cards_to_listings(
        self,
        html: str,
        context: ScanContext,
        *,
        ethnicity_default: str | None = None,
        evergreen: bool = False,
    ) -> list[AuditionListing]:
        soup = soup_from_html(html)
        base = str(self.config.start_urls[0])
        listings: list[AuditionListing] = []
        cards = soup.select(
            ".casting-call, .audition, .production, article, .call, section.casting"
        )
        for card in cards:
            title = text_or_none(card.select_one("h1, h2, h3, .title, a"))
            if not title:
                continue
            # Skip pure navigation chrome
            if title.lower() in {"audition", "casting", "stay connected"}:
                continue
            link = card.select_one("a")
            href = abs_url(base, attr_str(link, "href")) or base
            blob = text_or_none(card) or title
            age_min, age_max = extract_age_range(blob)
            listings.append(
                listing_from_card(
                    source=self.config,
                    title=title,
                    url=href,
                    location="Los Angeles, CA",
                    compensation=text_or_none(card.select_one(".compensation, .pay")),
                    project_type=self.default_project_type,
                    description=blob,
                    roles=[
                        RoleData(
                            role_name="Performer",
                            role_type=self.default_role_type,
                            description=blob,
                            playing_age_minimum=age_min,
                            playing_age_maximum=age_max,
                            gender_requirement=extract_gender(blob),
                            ethnicity_requirement=extract_ethnicity(blob) or ethnicity_default,
                        )
                    ],
                )
            )
            if context.limit and len(listings) >= context.limit:
                break

        if not listings and evergreen:
            page_text = text_or_none(soup) or ""
            listings.append(
                listing_from_card(
                    source=self.config,
                    title=f"{self.config.name} Open Submissions",
                    url=base,
                    location="Los Angeles, CA",
                    project_type="staged_reading",
                    description=page_text[:2000],
                    compensation="See posting",
                    roles=[
                        RoleData(
                            role_name="Actor (rolling submissions)",
                            role_type="supporting",
                            description=page_text[:1000],
                            ethnicity_requirement=ethnicity_default,
                            gender_requirement="any",
                        )
                    ],
                )
            )
        return listings


class EastWestPlayersSource(_TheatrePageSource):
    async def collect(self, context: ScanContext) -> list[AuditionListing]:
        html = await self._load_html(context)
        return self._cards_to_listings(
            html,
            context,
            ethnicity_default="Asian American / AAPI",
        )


class CenterTheatreGroupSource(_TheatrePageSource):
    async def collect(self, context: ScanContext) -> list[AuditionListing]:
        html = await self._load_html(context)
        # Empty between seasons is a successful zero-result scan.
        return self._cards_to_listings(html, context)


class PlaygroundLASource(_TheatrePageSource):
    default_project_type = "staged_reading"

    async def collect(self, context: ScanContext) -> list[AuditionListing]:
        html = await self._load_html(context)
        return self._cards_to_listings(html, context, evergreen=True)
