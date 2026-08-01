"""BroadwayWorld LA auditions source."""

from __future__ import annotations

from pathlib import Path

from audition_watcher.schemas import AuditionListing, RoleData, ScanContext, SourceConfig
from audition_watcher.sources.base import (
    abs_url,
    attr_str,
    class_names,
    extract_age_range,
    extract_ethnicity,
    extract_gender,
    listing_from_card,
    read_fixture,
    soup_from_html,
    text_or_none,
)


class BroadwayWorldSource:
    def __init__(self, config: SourceConfig, *, project_root: Path) -> None:
        self.config = config
        self.project_root = project_root
        self.source_id = config.id

    async def collect(self, context: ScanContext) -> list[AuditionListing]:
        html = None
        if context.use_fixtures:
            html = read_fixture(self.project_root, self.config.fixture_path)
        if html is None:
            import httpx

            async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:
                response = await client.get(str(self.config.start_urls[0]))
                response.raise_for_status()
                html = response.text

        soup = soup_from_html(html)
        base = str(self.config.start_urls[0])
        listings: list[AuditionListing] = []
        cards = soup.select(".audition, .audition-listing, article.audition, .bw-audition, li")
        for card in cards:
            link = card.select_one("a[href*='audition'], a[href*='Audition'], a")
            title = text_or_none(card.select_one(".title, h2, h3")) or text_or_none(link)
            if not title or len(title) < 5:
                continue
            title_looks_relevant = any(
                key in title.lower()
                for key in ("epa", "audition", "casting", "seeking", "musical", "play")
            )
            class_looks_relevant = "audition" in class_names(card).lower()
            if not title_looks_relevant and not class_looks_relevant:
                continue
            href = abs_url(base, attr_str(link, "href")) or base
            blob = text_or_none(card) or title
            age_min, age_max = extract_age_range(blob)
            listings.append(
                listing_from_card(
                    source=self.config,
                    title=title,
                    url=href,
                    location="Los Angeles, CA"
                    if "los angeles" in blob.lower() or "la" in blob.lower()
                    else text_or_none(card.select_one(".location")),
                    compensation=text_or_none(card.select_one(".pay, .compensation")),
                    project_type="theatre",
                    description=blob,
                    union_status="AEA"
                    if "equity" in blob.lower() or "epa" in blob.lower()
                    else None,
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
