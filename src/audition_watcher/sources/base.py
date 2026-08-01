"""Shared helpers for HTML source adapters."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from audition_watcher.dates import parse_date_text
from audition_watcher.deduplication import canonicalize_url, enrich_listing
from audition_watcher.schemas import AuditionListing, ParsedDate, RoleData, SourceConfig

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


async def fetch_html_httpx(url: str) -> str:
    import httpx

    async with httpx.AsyncClient(
        follow_redirects=True,
        timeout=45.0,
        headers=BROWSER_HEADERS,
    ) as client:
        response = await client.get(url)
        response.raise_for_status()
        return response.text


async def fetch_html_playwright(
    config: SourceConfig,
    url: str,
    *,
    headed: bool = False,
) -> str:
    from audition_watcher.browser import BrowserManager

    manager = BrowserManager(headed=headed)
    await manager.start()
    try:
        async with manager.source_context(config) as page:
            await page.goto(url, wait_until="domcontentloaded")
            await manager.rate_limit(config)
            # Give JS-rendered boards a moment to populate.
            await page.wait_for_timeout(1500)
            return await page.content()
    finally:
        await manager.stop()


def read_fixture(project_root: Path, fixture_path: str | None) -> str | None:
    if not fixture_path:
        return None
    path = Path(fixture_path)
    if not path.is_absolute():
        path = project_root / path
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8")


def text_or_none(node: Tag | None) -> str | None:
    if node is None:
        return None
    text = node.get_text(" ", strip=True)
    return text or None


def attr_str(node: Tag | None, name: str) -> str | None:
    if node is None:
        return None
    value = node.get(name)
    if isinstance(value, list):
        return value[0] if value else None
    if isinstance(value, str):
        return value
    return None


def class_names(node: Tag) -> str:
    value = node.get("class")
    if isinstance(value, list):
        return " ".join(str(item) for item in value)
    if isinstance(value, str):
        return value
    return ""


def abs_url(base: str, href: str | None) -> str | None:
    if not href:
        return None
    return canonicalize_url(urljoin(base, href))


def detect_paid(text: str | None) -> bool | None:
    if not text:
        return None
    lowered = text.lower()
    if "unpaid" in lowered or "no pay" in lowered:
        return False
    if "paid" in lowered or "$" in text or "weekly minimum" in lowered:
        return True
    return None


def detect_background(text: str | None) -> bool:
    if not text:
        return False
    lowered = text.lower()
    return any(term in lowered for term in ("background only", "extra", "extras", "atmosphere"))


def extract_age_range(text: str | None) -> tuple[int | None, int | None]:
    if not text:
        return None, None
    match = re.search(
        r"(?:age[ds]?\s*)?(\d{1,2})\s*[–\-to]+\s*(\d{1,2})",
        text,
        flags=re.IGNORECASE,
    )
    if match:
        return int(match.group(1)), int(match.group(2))
    single = re.search(r"(?:age[ds]?\s*)(\d{1,2})s\b", text, flags=re.IGNORECASE)
    if single:
        base = int(single.group(1))
        return base, base + 9
    return None, None


def extract_gender(text: str | None) -> str | None:
    if not text:
        return None
    lowered = text.lower()
    if "female" in lowered or "woman" in lowered:
        return "female"
    if "male" in lowered or "man" in lowered:
        return "male"
    if "any gender" in lowered or "all genders" in lowered:
        return "any"
    return None


def extract_ethnicity(text: str | None) -> str | None:
    if not text:
        return None
    patterns = [
        r"any ethnicity",
        r"all ethnicities",
        r"open ethnicity",
        r"asian american",
        r"asian",
        r"aapi",
        r"east asian",
        r"southeast asian",
        r"south asian",
        r"pacific islander",
        r"black",
        r"african american",
        r"latino",
        r"latina",
        r"latinx",
        r"hispanic",
        r"white",
        r"caucasian",
        r"middle eastern",
        r"indigenous",
        r"native american",
    ]
    lowered = text.lower()
    for pattern in patterns:
        if re.search(pattern, lowered):
            return pattern
    return None


def parse_roles_from_blocks(blocks: list[Tag]) -> list[RoleData]:
    roles: list[RoleData] = []
    for block in blocks:
        name = text_or_none(block.select_one(".role-name")) or text_or_none(block)
        if not name:
            continue
        description = text_or_none(block.select_one(".role-description")) or text_or_none(block)
        age_min, age_max = extract_age_range(description or name)
        roles.append(
            RoleData(
                role_name=name.split(":")[0].strip("[] ")[:120],
                role_type=text_or_none(block.select_one(".role-type")),
                description=description,
                playing_age_minimum=age_min,
                playing_age_maximum=age_max,
                gender_requirement=extract_gender(description),
                ethnicity_requirement=extract_ethnicity(description),
                is_background_only=detect_background(description),
            )
        )
    return roles


def listing_from_card(
    *,
    source: SourceConfig,
    title: str,
    url: str,
    deadline_text: str | None = None,
    location: str | None = None,
    compensation: str | None = None,
    project_type: str | None = None,
    description: str | None = None,
    production_company: str | None = None,
    roles: list[RoleData] | None = None,
    external_id: str | None = None,
    union_status: str | None = None,
    audition_format: str | None = None,
) -> AuditionListing:
    deadline: ParsedDate | None = None
    if deadline_text:
        deadline = parse_date_text(deadline_text)
    listing = AuditionListing(
        source_id=source.id,
        external_id=external_id or canonicalize_url(url),
        source_url=url,
        canonical_url=canonicalize_url(url),
        project_title=title,
        production_company=production_company,
        project_type=project_type,
        union_status=union_status,
        location=location,
        compensation=compensation,
        paid=detect_paid(compensation),
        project_description=description,
        submission_deadline=deadline,
        audition_format=audition_format,
        roles=roles
        or [
            RoleData(
                role_name="Open Role",
                description=description,
                playing_age_minimum=None,
                playing_age_maximum=None,
                gender_requirement=extract_gender(description),
                ethnicity_requirement=extract_ethnicity(description),
                is_background_only=detect_background(description),
            )
        ],
        raw_text=description,
    )
    return enrich_listing(listing)


def soup_from_html(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")
