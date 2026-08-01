"""Scan orchestration: collect, match, dedupe, persist."""

from __future__ import annotations

import traceback
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from audition_watcher.config import Settings, load_criteria, load_sources, project_root
from audition_watcher.database import (
    ScanLockError,
    acquire_scan_lock,
    create_db_engine,
    ensure_data_dirs,
    init_db,
    session_scope,
)
from audition_watcher.dates import is_confidently_expired
from audition_watcher.deduplication import (
    classify_observation,
    enrich_listing,
    fingerprint,
)
from audition_watcher.matching import evaluate_listing
from audition_watcher.models import (
    AuditionListingRecord,
    MatchResultRecord,
    RoleRecord,
    ScanRunRecord,
    SourceRecord,
)
from audition_watcher.notifications import (
    already_notified,
    build_providers,
    record_notification,
    send_digest,
    sort_digest_items,
)
from audition_watcher.run_report import format_run_report
from audition_watcher.schemas import (
    AuditionDigest,
    AuditionListing,
    CriteriaConfig,
    DigestItem,
    ListingStatus,
    MatchStatus,
    RoleData,
    ScanContext,
    ScanStatus,
    SourceConfig,
)
from audition_watcher.sources import load_enabled_sources


@dataclass
class PersistedMatch:
    listing_id: int
    role_id: int
    content_hash: str
    item: DigestItem


@dataclass
class ScanOutcome:
    scan_run_id: str
    digest: AuditionDigest
    report: str
    locked: bool = False
    exit_code: int = 0
    failures: list[str] = field(default_factory=list)


def upsert_source(session: Session, config: SourceConfig) -> SourceRecord:
    record = session.get(SourceRecord, config.id)
    if record is None:
        record = SourceRecord(
            id=config.id,
            name=config.name,
            adapter_type=config.adapter.value,
            enabled=config.enabled,
        )
        session.add(record)
    else:
        record.name = config.name
        record.adapter_type = config.adapter.value
        record.enabled = config.enabled
    session.flush()
    return record


def find_existing_listing(
    session: Session,
    listing: AuditionListing,
    fp: str,
) -> AuditionListingRecord | None:
    if listing.external_id:
        existing = session.scalar(
            select(AuditionListingRecord).where(
                AuditionListingRecord.source_id == listing.source_id,
                AuditionListingRecord.external_id == listing.external_id,
            )
        )
        if existing:
            return existing
    existing = session.scalar(
        select(AuditionListingRecord).where(
            AuditionListingRecord.canonical_url == listing.canonical_url
        )
    )
    if existing:
        return existing
    return session.scalar(
        select(AuditionListingRecord).where(AuditionListingRecord.fingerprint == fp)
    )


def persist_listing(
    session: Session,
    listing: AuditionListing,
    observation: ListingStatus,
) -> AuditionListingRecord:
    listing = enrich_listing(listing)
    fp = fingerprint(listing)
    assert listing.content_hash is not None
    existing = find_existing_listing(session, listing, fp)
    now = datetime.now(UTC)
    deadline_date = None
    deadline_text = None
    if listing.submission_deadline:
        deadline_text = listing.submission_deadline.original_text
        if listing.submission_deadline.value:
            deadline_date = listing.submission_deadline.value.isoformat()

    payload = listing.model_dump(mode="json")
    if existing is None:
        record = AuditionListingRecord(
            source_id=listing.source_id,
            external_id=listing.external_id,
            source_url=listing.source_url,
            canonical_url=listing.canonical_url,
            alternate_urls=listing.alternate_urls,
            project_title=listing.project_title,
            production_company=listing.production_company,
            casting_office=listing.casting_office,
            project_type=listing.project_type,
            union_status=listing.union_status,
            location=listing.location,
            local_hire=listing.local_hire,
            audition_format=listing.audition_format,
            submission_deadline_text=deadline_text,
            submission_deadline_date=deadline_date,
            compensation=listing.compensation,
            paid=listing.paid,
            usage_buyout_terms=listing.usage_buyout_terms,
            conflicts=listing.conflicts,
            submission_requirements=listing.submission_requirements,
            project_description=listing.project_description,
            content_hash=listing.content_hash,
            fingerprint=fp,
            listing_status=observation.value,
            first_seen_at=now,
            last_seen_at=now,
            payload=payload,
        )
        session.add(record)
        session.flush()
        for role in listing.roles:
            session.add(_role_record(record.id, role))
        session.flush()
        session.refresh(record)
        return record

    existing.last_seen_at = now
    existing.listing_status = observation.value
    if observation == ListingStatus.UNCHANGED:
        session.flush()
        return existing

    existing.source_url = listing.source_url
    existing.canonical_url = listing.canonical_url
    existing.alternate_urls = listing.alternate_urls
    existing.project_title = listing.project_title
    existing.production_company = listing.production_company
    existing.casting_office = listing.casting_office
    existing.project_type = listing.project_type
    existing.union_status = listing.union_status
    existing.location = listing.location
    existing.local_hire = listing.local_hire
    existing.audition_format = listing.audition_format
    existing.submission_deadline_text = deadline_text
    existing.submission_deadline_date = deadline_date
    existing.compensation = listing.compensation
    existing.paid = listing.paid
    existing.usage_buyout_terms = listing.usage_buyout_terms
    existing.conflicts = listing.conflicts
    existing.submission_requirements = listing.submission_requirements
    existing.project_description = listing.project_description
    existing.content_hash = listing.content_hash
    existing.fingerprint = fp
    existing.payload = payload

    # Clear dependent match rows before replacing roles (FK safety).
    for match in list(existing.matches):
        session.delete(match)
    session.flush()
    existing.roles.clear()
    session.flush()
    for role in listing.roles:
        session.add(_role_record(existing.id, role))
    session.flush()
    session.refresh(existing)
    return existing


def _role_record(listing_id: int, role: RoleData) -> RoleRecord:
    return RoleRecord(
        listing_id=listing_id,
        role_name=role.role_name,
        role_type=role.role_type,
        description=role.description,
        playing_age_minimum=role.playing_age_minimum,
        playing_age_maximum=role.playing_age_maximum,
        gender_requirement=role.gender_requirement,
        ethnicity_requirement=role.ethnicity_requirement,
        language_requirements=role.language_requirements,
        accent_requirements=role.accent_requirements,
        special_skills=role.special_skills,
        nudity_or_intimacy=role.nudity_or_intimacy,
        is_background_only=role.is_background_only,
        payload=role.model_dump(mode="json"),
    )


def to_digest_item(
    listing: AuditionListing,
    *,
    role_name: str,
    score: float,
    explanation: str,
    priority,
    observation: ListingStatus,
    concerns: list[str],
) -> DigestItem:
    deadline = None
    if listing.submission_deadline:
        deadline = (
            listing.submission_deadline.value.isoformat()
            if listing.submission_deadline.value
            else listing.submission_deadline.original_text
        )
    production_dates = ", ".join(d.original_text for d in listing.performance_dates) or None
    return DigestItem(
        observation=observation,
        project_title=listing.project_title,
        role_name=role_name,
        project_type=listing.project_type,
        production_company=listing.production_company,
        location=listing.location,
        audition_format=listing.audition_format,
        union_status=listing.union_status,
        compensation=listing.compensation,
        deadline=deadline,
        production_dates=production_dates,
        match_score=score,
        match_explanation=explanation,
        concerns=concerns,
        canonical_url=listing.canonical_url,
        priority=priority,
        commercial_terms=listing.commercial_terms,
    )


async def run_scan(
    *,
    source_id: str | None = None,
    headed: bool = False,
    dry_run: bool = False,
    limit: int | None = None,
    since: datetime | None = None,
    minimum_score: float | None = None,
    include_unchanged: bool = False,
    use_fixtures: bool = False,
    notify: bool = False,
    settings: Settings | None = None,
) -> ScanOutcome:
    ensure_data_dirs()
    cfg = settings or Settings()
    root = project_root()
    criteria = load_criteria()
    if minimum_score is not None:
        criteria.matching.minimum_score = minimum_score
    sources_config = load_sources()
    engine = init_db(create_db_engine(cfg.database_url if dry_run is False else None))

    scan_run_id = uuid.uuid4().hex[:12]
    context = ScanContext(
        scan_run_id=scan_run_id,
        headed=headed,
        dry_run=dry_run,
        limit=limit,
        since=since,
        use_fixtures=use_fixtures,
        artifacts_dir=str(root / "data" / "artifacts"),
        project_root=str(root),
    )

    with session_scope(engine) as session:
        try:
            with acquire_scan_lock(session):
                return await _execute_scan(
                    session=session,
                    context=context,
                    criteria=criteria,
                    sources_config=sources_config.sources,
                    source_id=source_id,
                    include_unchanged=include_unchanged,
                    notify=notify,
                    settings=cfg,
                )
        except ScanLockError as exc:
            digest = AuditionDigest(
                scan_run_id=scan_run_id,
                generated_at=datetime.now(UTC),
                summary=str(exc),
            )
            return ScanOutcome(
                scan_run_id=scan_run_id,
                digest=digest,
                report=str(exc),
                locked=True,
                exit_code=0,
            )


async def _execute_scan(
    *,
    session: Session,
    context: ScanContext,
    criteria: CriteriaConfig,
    sources_config: list[SourceConfig],
    source_id: str | None,
    include_unchanged: bool,
    notify: bool,
    settings: Settings,
) -> ScanOutcome:
    started = datetime.now(UTC)
    run = ScanRunRecord(
        id=context.scan_run_id,
        started_at=started,
        status=ScanStatus.RUNNING.value,
    )
    session.add(run)
    session.commit()

    root = Path(context.project_root)
    adapters = load_enabled_sources(sources_config, root, only_source_id=source_id)
    config_by_id = {s.id: s for s in sources_config}
    failures: list[str] = []
    persisted_matches: list[PersistedMatch] = []
    listings_examined = 0
    roles_examined = 0
    new_matches = 0
    updated_matches = 0
    sources_succeeded = 0
    sources_failed = 0

    for adapter in adapters:
        config = config_by_id[adapter.source_id]
        upsert_source(session, config)
        run.sources_attempted += 1
        session.commit()
        try:
            listings = await adapter.collect(context)
            source_rec = session.get(SourceRecord, config.id)
            if source_rec:
                source_rec.last_successful_scan = datetime.now(UTC)
                source_rec.consecutive_failure_count = 0
            sources_succeeded += 1
        except Exception as exc:
            sources_failed += 1
            message = f"{adapter.source_id}: {exc}"
            failures.append(message)
            source_rec = session.get(SourceRecord, config.id)
            if source_rec:
                source_rec.last_failure = datetime.now(UTC)
                source_rec.consecutive_failure_count += 1
            artifact_dir = Path(context.artifacts_dir) / context.scan_run_id / adapter.source_id
            artifact_dir.mkdir(parents=True, exist_ok=True)
            (artifact_dir / "error.txt").write_text(
                f"{message}\n\n{traceback.format_exc()}",
                encoding="utf-8",
            )
            session.commit()
            continue

        for listing in listings:
            listing = enrich_listing(listing)
            listings_examined += 1
            fp = fingerprint(listing)
            existing = find_existing_listing(session, listing, fp)
            expired = is_confidently_expired(listing.submission_deadline)
            observation = classify_observation(
                existing_hash=existing.content_hash if existing else None,
                existing_status=existing.listing_status if existing else None,
                new_hash=listing.content_hash or "",
                is_expired=expired,
            )
            listing.listing_status = observation
            if context.dry_run:
                record_id = existing.id if existing else -1
                role_records = existing.roles if existing else []
            else:
                record = persist_listing(session, listing, observation)
                record_id = record.id
                role_records = list(record.roles)

            matches = evaluate_listing(listing, criteria)
            roles_examined += len(matches)
            for match in matches:
                if match.status == MatchStatus.REJECTED:
                    continue
                if match.score < criteria.matching.minimum_score:
                    continue
                if observation == ListingStatus.UNCHANGED and not include_unchanged:
                    continue
                if observation not in {
                    ListingStatus.NEW,
                    ListingStatus.UPDATED,
                    ListingStatus.UNCHANGED,
                }:
                    continue

                role_record = next(
                    (r for r in role_records if r.role_name == match.role.role_name),
                    role_records[0] if role_records else None,
                )
                if role_record is None or role_record.id is None:
                    continue
                role_id = role_record.id
                if not context.dry_run:
                    session.add(
                        MatchResultRecord(
                            listing_id=record_id,
                            role_id=role_id,
                            match_score=match.score,
                            match_status=match.status.value,
                            matched_criteria=match.explanation.matched_criteria,
                            failed_criteria=match.explanation.failed_criteria,
                            ambiguous_criteria=match.explanation.ambiguous_criteria,
                            explanation=match.explanation.summary,
                            priority=match.priority.value,
                            evaluated_at=match.evaluated_at,
                            observation=observation.value,
                            notified=False,
                        )
                    )

                item = to_digest_item(
                    listing,
                    role_name=match.role.role_name,
                    score=match.score,
                    explanation=match.explanation.summary,
                    priority=match.priority,
                    observation=observation,
                    concerns=match.explanation.ambiguous_criteria
                    + match.explanation.failed_criteria,
                )
                persisted_matches.append(
                    PersistedMatch(
                        listing_id=record_id,
                        role_id=role_id,
                        content_hash=listing.content_hash or "",
                        item=item,
                    )
                )
                if observation == ListingStatus.NEW:
                    new_matches += 1
                elif observation == ListingStatus.UPDATED:
                    updated_matches += 1
        session.commit()

    items = sort_digest_items([m.item for m in persisted_matches])
    digest = AuditionDigest(
        scan_run_id=context.scan_run_id,
        generated_at=datetime.now(UTC),
        items=items,
        source_failures=failures,
        summary=(
            f"{len(items)} notify candidate(s); "
            f"{sources_succeeded} source(s) ok, {sources_failed} failed"
        ),
    )

    if notify:
        should_notify = bool(items) or criteria.notifications.notify_when_no_matches
        if should_notify:
            providers = build_providers(settings, criteria.notifications.providers)
            # Filter idempotent notifications
            deliverable: list[DigestItem] = []
            for match in persisted_matches:
                include = True
                if not context.dry_run and match.listing_id > 0 and match.role_id > 0:
                    for provider in providers:
                        if already_notified(
                            session,
                            listing_id=match.listing_id,
                            role_id=match.role_id,
                            content_hash=match.content_hash,
                            channel=provider.name,
                        ):
                            include = False
                            break
                if include:
                    deliverable.append(match.item)
            digest.items = sort_digest_items(deliverable)
            if digest.items or criteria.notifications.notify_when_no_matches:
                await send_digest(digest, providers)
                if not context.dry_run:
                    for match in persisted_matches:
                        if match.item not in digest.items:
                            continue
                        for provider in providers:
                            record_notification(
                                session,
                                listing_id=match.listing_id,
                                role_id=match.role_id,
                                content_hash=match.content_hash,
                                channel=provider.name,
                            )
                    session.commit()

    run.completed_at = datetime.now(UTC)
    run.status = ScanStatus.COMPLETED.value
    run.sources_succeeded = sources_succeeded
    run.sources_failed = sources_failed
    run.listings_examined = listings_examined
    run.roles_examined = roles_examined
    run.new_matches = new_matches
    run.updated_matches = updated_matches
    run.error_summary = "; ".join(failures) if failures else None
    session.commit()

    # Source-only failures should not fail the whole run.
    exit_code = 0
    report = format_run_report(run)
    return ScanOutcome(
        scan_run_id=context.scan_run_id,
        digest=digest,
        report=report,
        failures=failures,
        exit_code=exit_code,
    )


def list_matches(
    *,
    minimum_score: float = 0.0,
    since: datetime | None = None,
    limit: int = 50,
) -> list[MatchResultRecord]:
    engine = create_db_engine()
    with session_scope(engine) as session:
        stmt = select(MatchResultRecord).where(MatchResultRecord.match_score >= minimum_score)
        if since is not None:
            stmt = stmt.where(MatchResultRecord.evaluated_at >= since)
        stmt = stmt.order_by(MatchResultRecord.evaluated_at.desc()).limit(limit)
        return list(session.scalars(stmt))


def get_run(run_id: str) -> ScanRunRecord | None:
    engine = create_db_engine()
    with session_scope(engine) as session:
        return session.get(ScanRunRecord, run_id)
