"""SQLAlchemy persistence models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class SourceRecord(Base):
    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    adapter_type: Mapped[str] = mapped_column(String(64), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_successful_scan: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_failure: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consecutive_failure_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    listings: Mapped[list[AuditionListingRecord]] = relationship(back_populates="source")


class ScanRunRecord(Base):
    __tablename__ = "scan_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    sources_attempted: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sources_succeeded: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sources_failed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    listings_examined: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    roles_examined: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    new_matches: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_matches: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_summary: Mapped[str | None] = mapped_column(Text)


class AuditionListingRecord(Base):
    __tablename__ = "audition_listings"
    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="uq_listing_source_external"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id"), nullable=False, index=True)
    external_id: Mapped[str | None] = mapped_column(String(255), index=True)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    alternate_urls: Mapped[list] = mapped_column(JSON, default=list)
    project_title: Mapped[str] = mapped_column(String(512), nullable=False)
    production_company: Mapped[str | None] = mapped_column(String(255))
    casting_office: Mapped[str | None] = mapped_column(String(255))
    project_type: Mapped[str | None] = mapped_column(String(128))
    union_status: Mapped[str | None] = mapped_column(String(128))
    location: Mapped[str | None] = mapped_column(String(255))
    local_hire: Mapped[bool | None] = mapped_column(Boolean)
    audition_format: Mapped[str | None] = mapped_column(String(128))
    submission_deadline_text: Mapped[str | None] = mapped_column(Text)
    submission_deadline_date: Mapped[str | None] = mapped_column(String(32))
    compensation: Mapped[str | None] = mapped_column(Text)
    paid: Mapped[bool | None] = mapped_column(Boolean)
    usage_buyout_terms: Mapped[str | None] = mapped_column(Text)
    conflicts: Mapped[str | None] = mapped_column(Text)
    submission_requirements: Mapped[str | None] = mapped_column(Text)
    project_description: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    listing_status: Mapped[str] = mapped_column(String(32), nullable=False, default="new")
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    payload: Mapped[dict] = mapped_column(JSON, default=dict)

    source: Mapped[SourceRecord] = relationship(back_populates="listings")
    roles: Mapped[list[RoleRecord]] = relationship(
        back_populates="listing",
        cascade="all, delete-orphan",
    )
    matches: Mapped[list[MatchResultRecord]] = relationship(
        back_populates="listing",
        cascade="all, delete-orphan",
    )


class RoleRecord(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[int] = mapped_column(
        ForeignKey("audition_listings.id"),
        nullable=False,
        index=True,
    )
    role_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role_type: Mapped[str | None] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(Text)
    playing_age_minimum: Mapped[int | None] = mapped_column(Integer)
    playing_age_maximum: Mapped[int | None] = mapped_column(Integer)
    gender_requirement: Mapped[str | None] = mapped_column(String(128))
    ethnicity_requirement: Mapped[str | None] = mapped_column(String(255))
    language_requirements: Mapped[list] = mapped_column(JSON, default=list)
    accent_requirements: Mapped[list] = mapped_column(JSON, default=list)
    special_skills: Mapped[list] = mapped_column(JSON, default=list)
    nudity_or_intimacy: Mapped[bool | None] = mapped_column(Boolean)
    is_background_only: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)

    listing: Mapped[AuditionListingRecord] = relationship(back_populates="roles")
    matches: Mapped[list[MatchResultRecord]] = relationship(back_populates="role")


class MatchResultRecord(Base):
    __tablename__ = "match_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[int] = mapped_column(
        ForeignKey("audition_listings.id"),
        nullable=False,
        index=True,
    )
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), nullable=False, index=True)
    match_score: Mapped[float] = mapped_column(Float, nullable=False)
    match_status: Mapped[str] = mapped_column(String(32), nullable=False)
    matched_criteria: Mapped[list] = mapped_column(JSON, default=list)
    failed_criteria: Mapped[list] = mapped_column(JSON, default=list)
    ambiguous_criteria: Mapped[list] = mapped_column(JSON, default=list)
    explanation: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(32), nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    observation: Mapped[str] = mapped_column(String(32), nullable=False, default="new")
    notified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    listing: Mapped[AuditionListingRecord] = relationship(back_populates="matches")
    role: Mapped[RoleRecord] = relationship(back_populates="matches")


class NotificationEventRecord(Base):
    __tablename__ = "notification_events"
    __table_args__ = (
        UniqueConstraint(
            "listing_id",
            "role_id",
            "content_hash",
            "channel",
            name="uq_notification_idempotent",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("audition_listings.id"), nullable=False)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    channel: Mapped[str] = mapped_column(String(64), nullable=False)
    notified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    delivery_status: Mapped[str] = mapped_column(String(32), nullable=False)


class ScanLockRecord(Base):
    __tablename__ = "scan_locks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lock_name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    owner: Mapped[str] = mapped_column(String(128), nullable=False)
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
