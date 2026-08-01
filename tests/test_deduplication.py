"""Deduplication and hashing tests."""

from __future__ import annotations

from audition_watcher.deduplication import (
    canonicalize_url,
    classify_observation,
    content_hash,
    enrich_listing,
)
from audition_watcher.schemas import AuditionListing, ListingStatus, RoleData


def _listing(title: str = "Show", **kwargs) -> AuditionListing:
    data = dict(
        source_id="test",
        external_id="abc",
        source_url="https://example.com/show?utm_source=x",
        canonical_url="https://example.com/show?utm_source=x",
        project_title=title,
        location="Los Angeles",
        compensation="Paid",
        union_status="AEA",
        roles=[RoleData(role_name="Lead", role_type="lead", description="Female Asian 30")],
    )
    data.update(kwargs)
    return AuditionListing(**data)


def test_url_canonicalization_strips_tracking() -> None:
    url = canonicalize_url(
        "https://WWW.Example.com/path/?utm_source=a&utm_medium=b&fbclid=1&keep=1"
    )
    assert "utm_source" not in url
    assert "fbclid" not in url
    assert "keep=1" in url
    assert "www." not in url


def test_content_hash_stable_across_whitespace() -> None:
    a = enrich_listing(_listing())
    b = enrich_listing(
        _listing(
            roles=[
                RoleData(
                    role_name="Lead",
                    role_type="lead",
                    description="Female   Asian\n30",
                )
            ]
        )
    )
    assert a.content_hash == b.content_hash


def test_meaningful_update_changes_hash() -> None:
    a = enrich_listing(_listing())
    b = enrich_listing(_listing(compensation="Unpaid"))
    assert a.content_hash != b.content_hash


def test_classify_new_updated_unchanged() -> None:
    assert (
        classify_observation(
            existing_hash=None,
            existing_status=None,
            new_hash="abc",
            is_expired=False,
        )
        == ListingStatus.NEW
    )
    assert (
        classify_observation(
            existing_hash="abc",
            existing_status="new",
            new_hash="abc",
            is_expired=False,
        )
        == ListingStatus.UNCHANGED
    )
    assert (
        classify_observation(
            existing_hash="abc",
            existing_status="new",
            new_hash="def",
            is_expired=False,
        )
        == ListingStatus.UPDATED
    )


def test_duplicate_detection_same_hash() -> None:
    first = enrich_listing(_listing())
    second = enrich_listing(_listing())
    assert first.content_hash == second.content_hash
    assert content_hash(first) == content_hash(second)
