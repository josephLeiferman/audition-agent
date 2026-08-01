"""Playbill performer jobs source."""

from __future__ import annotations

import re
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


class PlaybillSource:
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

        # Detail-style fixture pages with SEEKING blocks
        seeking = soup.select(".role, .seeking-role, article .role-block")
        title = text_or_none(soup.select_one("h1, .job-title, .audition-title"))
        if title and seeking:
            roles = []
            for block in seeking:
                name = text_or_none(block.select_one(".role-name")) or text_or_none(block)
                desc = text_or_none(block.select_one(".role-description")) or text_or_none(block)
                age_min, age_max = extract_age_range(desc or "")
                roles.append(
                    RoleData(
                        role_name=(name or "Role").split(":")[0].strip("[] "),
                        role_type="principal",
                        description=desc,
                        playing_age_minimum=age_min,
                        playing_age_maximum=age_max,
                        gender_requirement=extract_gender(desc),
                        ethnicity_requirement=extract_ethnicity(desc),
                    )
                )
            listings.append(
                listing_from_card(
                    source=self.config,
                    title=title,
                    url=base,
                    deadline_text=text_or_none(soup.select_one(".deadline, .audition-date")),
                    location=text_or_none(soup.select_one(".location")),
                    compensation=text_or_none(soup.select_one(".salary, .compensation")),
                    project_type="musical"
                    if "musical" in (text_or_none(soup) or "").lower()
                    else "theatre",
                    description=text_or_none(soup.select_one(".description, .synopsis")),
                    production_company=text_or_none(soup.select_one(".company")),
                    roles=roles,
                    union_status=text_or_none(soup.select_one(".union")),
                    audition_format=text_or_none(soup.select_one(".format")),
                )
            )
            return listings

        cards = soup.select(".job, .job-listing, article.job, .pb-job, li.job")
        if not cards:
            # Fallback: anchors that look like job detail links
            for anchor in soup.select("a[href*='/job/']"):
                title_text = text_or_none(anchor)
                href = abs_url(base, attr_str(anchor, "href"))
                if not title_text or not href:
                    continue
                parent = anchor.parent
                blob = text_or_none(parent) or title_text
                if "performer" not in blob.lower() and "epa" not in title_text.lower():
                    # Prefer performer-looking rows when category is present
                    pass
                listings.append(
                    listing_from_card(
                        source=self.config,
                        title=title_text,
                        url=href,
                        location=_find_location(blob),
                        compensation=_find_comp(blob),
                        project_type="theatre",
                        description=blob,
                        roles=[
                            RoleData(
                                role_name="Performer",
                                role_type="principal",
                                description=blob,
                                gender_requirement=extract_gender(blob),
                                ethnicity_requirement=extract_ethnicity(blob),
                                playing_age_minimum=extract_age_range(blob)[0],
                                playing_age_maximum=extract_age_range(blob)[1],
                            )
                        ],
                    )
                )
                if context.limit and len(listings) >= context.limit:
                    break
            return listings

        for card in cards:
            title_node = card.select_one("a, h2, h3, .title")
            title_text = text_or_none(title_node)
            if not title_text:
                continue
            href = abs_url(base, attr_str(title_node, "href")) or base
            blob = text_or_none(card) or title_text
            listings.append(
                listing_from_card(
                    source=self.config,
                    title=title_text,
                    url=href,
                    deadline_text=_find_deadline(blob),
                    location=_find_location(blob),
                    compensation=_find_comp(blob),
                    project_type="theatre",
                    description=blob,
                    roles=[
                        RoleData(
                            role_name="Performer",
                            role_type="principal",
                            description=blob,
                            gender_requirement=extract_gender(blob),
                            ethnicity_requirement=extract_ethnicity(blob),
                            playing_age_minimum=extract_age_range(blob)[0],
                            playing_age_maximum=extract_age_range(blob)[1],
                        )
                    ],
                )
            )
            if context.limit and len(listings) >= context.limit:
                break
        return listings


def _find_location(text: str) -> str | None:
    match = re.search(
        r"(Los Angeles|Hollywood|Burbank|Long Beach|North Hollywood|CA)\b[^,]*,?\s*CA?",
        text,
        flags=re.IGNORECASE,
    )
    return match.group(0) if match else None


def _find_comp(text: str) -> str | None:
    match = re.search(r"(\$\d[\d,]*(?:\s*weekly(?:\s*minimum)?)?|Paid|Unpaid)", text, re.I)
    return match.group(0) if match else None


def _find_deadline(text: str) -> str | None:
    match = re.search(
        r"(Deadline[:\s]+[^\n]+|Submissions?\s+due[^\n]+|"
        r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z.]*\s+\d{1,2})",
        text,
        flags=re.IGNORECASE,
    )
    return match.group(0) if match else None
