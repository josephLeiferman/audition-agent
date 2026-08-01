"""Mandy LA talent jobs source."""

from __future__ import annotations

from pathlib import Path

from audition_watcher.schemas import AuditionListing, RoleData, ScanContext, SourceConfig
from audition_watcher.sources.base import (
    abs_url,
    attr_str,
    detect_background,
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


class MandySource:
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
            if "access denied" in html.lower() or "captcha" in html.lower():
                msg = (
                    "Mandy blocked automated access (403/CAPTCHA). "
                    "Leaving source enabled records the failure without bypassing protection."
                )
                raise RuntimeError(msg)

        soup = soup_from_html(html)
        base = str(self.config.start_urls[0])
        listings: list[AuditionListing] = []
        cards = soup.select(".job, .project, article, .listing, li.job-card")
        for card in cards:
            title = text_or_none(card.select_one("h2, h3, .title, a"))
            if not title:
                continue
            link = card.select_one("a")
            href = abs_url(base, attr_str(link, "href")) or base
            blob = text_or_none(card) or title
            background = detect_background(blob)
            age_min, age_max = extract_age_range(blob)
            role_type = "background" if background else "supporting"
            listings.append(
                listing_from_card(
                    source=self.config,
                    title=title,
                    url=href,
                    location="Los Angeles, CA"
                    if "los angeles" in blob.lower()
                    else text_or_none(card.select_one(".location")),
                    compensation=text_or_none(card.select_one(".pay, .compensation")),
                    project_type=_infer_project_type(blob),
                    description=blob,
                    roles=[
                        RoleData(
                            role_name=title[:80],
                            role_type=role_type,
                            description=blob,
                            playing_age_minimum=age_min,
                            playing_age_maximum=age_max,
                            gender_requirement=extract_gender(blob),
                            ethnicity_requirement=extract_ethnicity(blob),
                            is_background_only=background,
                        )
                    ],
                )
            )
            if context.limit and len(listings) >= context.limit:
                break
        return listings


def _infer_project_type(text: str) -> str:
    lowered = text.lower()
    if "commercial" in lowered:
        return "commercial"
    if "voice" in lowered:
        return "voiceover"
    if "theatre" in lowered or "theater" in lowered or "stage" in lowered:
        return "theatre"
    if "tv" in lowered or "television" in lowered:
        return "television"
    if "film" in lowered:
        return "feature_film"
    return "commercial"
