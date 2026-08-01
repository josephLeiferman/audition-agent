"""URL canonicalization, content hashing, and deduplication."""

from __future__ import annotations

import hashlib
import json
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from audition_watcher.schemas import AuditionListing, ListingStatus, RoleData

TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "_ga",
}


def canonicalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    path = parts.path.rstrip("/") or "/"
    query_items = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k.lower() not in TRACKING_PARAMS
    ]
    query = urlencode(sorted(query_items))
    return urlunsplit((scheme, netloc, path, query, ""))


def _normalize_text(value: str | None) -> str:
    if not value:
        return ""
    collapsed = re.sub(r"\s+", " ", value).strip().lower()
    return collapsed


def content_hash(listing: AuditionListing) -> str:
    roles_payload = [
        {
            "role_name": _normalize_text(role.role_name),
            "role_type": _normalize_text(role.role_type),
            "description": _normalize_text(role.description),
            "playing_age_minimum": role.playing_age_minimum,
            "playing_age_maximum": role.playing_age_maximum,
            "gender_requirement": _normalize_text(role.gender_requirement),
            "ethnicity_requirement": _normalize_text(role.ethnicity_requirement),
        }
        for role in sorted(listing.roles, key=lambda r: r.role_name.lower())
    ]
    payload = {
        "project_title": _normalize_text(listing.project_title),
        "roles": roles_payload,
        "deadline": _normalize_text(
            listing.submission_deadline.original_text if listing.submission_deadline else None
        ),
        "audition_dates": [_normalize_text(d.original_text) for d in listing.audition_dates],
        "performance_dates": [_normalize_text(d.original_text) for d in listing.performance_dates],
        "compensation": _normalize_text(listing.compensation),
        "location": _normalize_text(listing.location),
        "union_status": _normalize_text(listing.union_status),
        "usage_terms": _normalize_text(listing.usage_buyout_terms),
        "submission_requirements": _normalize_text(listing.submission_requirements),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def fingerprint(listing: AuditionListing) -> str:
    role_names = "|".join(sorted(_normalize_text(r.role_name) for r in listing.roles))
    deadline = ""
    if listing.submission_deadline and listing.submission_deadline.value:
        deadline = listing.submission_deadline.value.isoformat()
    elif listing.submission_deadline:
        deadline = _normalize_text(listing.submission_deadline.original_text)
    payload = "|".join(
        [
            _normalize_text(listing.project_title),
            _normalize_text(listing.production_company),
            role_names,
            _normalize_text(listing.location),
            deadline,
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def enrich_listing(listing: AuditionListing) -> AuditionListing:
    listing.canonical_url = canonicalize_url(listing.canonical_url or listing.source_url)
    listing.source_url = listing.source_url or listing.canonical_url
    listing.content_hash = content_hash(listing)
    return listing


def classify_observation(
    *,
    existing_hash: str | None,
    existing_status: str | None,
    new_hash: str,
    is_expired: bool,
    is_closed: bool = False,
) -> ListingStatus:
    if is_closed:
        return ListingStatus.CLOSED
    if is_expired:
        return ListingStatus.EXPIRED
    if existing_hash is None:
        return ListingStatus.NEW
    if existing_hash == new_hash:
        return ListingStatus.UNCHANGED
    return ListingStatus.UPDATED


def role_key(role: RoleData) -> str:
    return f"{_normalize_text(role.role_name)}::{_normalize_text(role.role_type)}"
