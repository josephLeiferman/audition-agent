"""Notification idempotency and scan integration tests."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from audition_watcher.config import Settings
from audition_watcher.database import create_db_engine, init_db, session_scope
from audition_watcher.notifications import (
    already_notified,
    digest_subject,
    format_digest_html,
    format_digest_text,
    record_notification,
)
from audition_watcher.scanner import run_scan
from audition_watcher.schemas import AuditionDigest, DigestItem, ListingStatus, Priority


def _sample_digest(*, empty: bool = False) -> AuditionDigest:
    items = []
    if not empty:
        items = [
            DigestItem(
                observation=ListingStatus.NEW,
                project_title="New Work Staged Reading",
                role_name="Maya",
                project_type="staged_reading",
                production_company="East West Players",
                location="Los Angeles",
                audition_format="self-tape",
                union_status="AEA",
                compensation="Paid stipend",
                deadline="2026-08-20",
                production_dates=None,
                match_score=0.85,
                match_explanation=(
                    "score=0.85; status=matched; "
                    "matched=deadline_active,playing_age_overlap,gender_match,"
                    "ethnicity_specific_match,location_la_match; failed=none; ambiguous=none"
                ),
                concerns=[],
                canonical_url="https://example.com/show",
                priority=Priority.HIGH,
            )
        ]
    return AuditionDigest(
        scan_run_id="abc",
        generated_at=datetime(2026, 8, 1, 18, 0, tzinfo=UTC),
        items=items,
        summary="ignored technical summary",
    )


def test_format_digest_is_human_friendly() -> None:
    digest = _sample_digest()
    text = format_digest_text(digest)
    assert "New Work Staged Reading" in text
    assert "Maya" in text
    assert "Why it fits" in text
    assert "Ethnicity specifically matches" in text
    assert "run abc" not in text
    assert "notify candidate" not in text.lower()
    assert digest_subject(digest) == "1 audition match: New Work Staged Reading"


def test_format_digest_html_includes_styled_card() -> None:
    digest = _sample_digest()
    markup = format_digest_html(digest)
    assert "<html" in markup
    assert "View casting details" in markup
    assert "New Work Staged Reading" in markup
    assert "Strong match" in markup
    assert "run abc" not in markup


def test_empty_digest_copy() -> None:
    digest = _sample_digest(empty=True)
    text = format_digest_text(digest)
    html_body = format_digest_html(digest)
    assert "No new or updated audition matches" in text
    assert "All quiet for now" in html_body
    assert digest_subject(digest) == "Audition Watcher — no new matches today"


def test_notification_idempotency(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    engine = init_db(create_db_engine(f"sqlite:///{db_path}"))
    with session_scope(engine) as session:
        # Minimal FK graph
        from audition_watcher.models import (
            AuditionListingRecord,
            RoleRecord,
            SourceRecord,
        )

        session.add(
            SourceRecord(
                id="test",
                name="Test",
                adapter_type="static_html",
                enabled=True,
                consecutive_failure_count=0,
            )
        )
        session.flush()
        listing = AuditionListingRecord(
            source_id="test",
            external_id="1",
            source_url="https://example.com/1",
            canonical_url="https://example.com/1",
            alternate_urls=[],
            project_title="Show",
            content_hash="hash1",
            fingerprint="fp1",
            listing_status="new",
            first_seen_at=datetime.now(UTC),
            last_seen_at=datetime.now(UTC),
            payload={},
        )
        session.add(listing)
        session.flush()
        role = RoleRecord(
            listing_id=listing.id,
            role_name="Lead",
            is_background_only=False,
            language_requirements=[],
            accent_requirements=[],
            special_skills=[],
            payload={},
        )
        session.add(role)
        session.flush()
        record_notification(
            session,
            listing_id=listing.id,
            role_id=role.id,
            content_hash="hash1",
            channel="console",
        )
        session.flush()
        assert already_notified(
            session,
            listing_id=listing.id,
            role_id=role.id,
            content_hash="hash1",
            channel="console",
        )
        # Second record should be no-op
        record_notification(
            session,
            listing_id=listing.id,
            role_id=role.id,
            content_hash="hash1",
            channel="console",
        )


@pytest.mark.asyncio
async def test_scan_with_fixtures_isolates_gated_disabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "scan.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setenv("NOTIFICATION_PROVIDERS", "console")
    settings = Settings(
        DATABASE_URL=f"sqlite:///{db_path}",
        NOTIFICATION_PROVIDERS="console",
    )
    # Force console even if criteria.yaml lists email.
    from audition_watcher import scanner as scanner_mod

    original_load = scanner_mod.load_criteria

    def _criteria_with_console():
        criteria = original_load()
        criteria.notifications.providers = ["console"]
        return criteria

    monkeypatch.setattr(scanner_mod, "load_criteria", _criteria_with_console)
    outcome = await run_scan(
        use_fixtures=True,
        notify=True,
        settings=settings,
        source_id="example-theatre",
    )
    assert outcome.exit_code == 0
    assert outcome.scan_run_id
    # Background-only should be excluded; Maya/Jordan should match
    assert any(item.role_name == "Maya" for item in outcome.digest.items)
