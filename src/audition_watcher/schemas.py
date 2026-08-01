"""Pydantic schemas for configuration and domain objects."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator


class AdapterType(StrEnum):
    STATIC_HTML = "static_html"
    PLAYWRIGHT = "playwright"
    CUSTOM = "custom"


class ListingStatus(StrEnum):
    NEW = "new"
    UPDATED = "updated"
    UNCHANGED = "unchanged"
    EXPIRED = "expired"
    CLOSED = "closed"


class MatchStatus(StrEnum):
    MATCHED = "matched"
    REJECTED = "rejected"
    AMBIGUOUS = "ambiguous"


class Priority(StrEnum):
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


class ScanStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    LOCKED = "locked"


class DeliveryStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    SKIPPED = "skipped"


class PlayingAgeCriteria(BaseModel):
    minimum: int = Field(ge=0, le=120)
    maximum: int = Field(ge=0, le=120)

    @model_validator(mode="after")
    def validate_range(self) -> PlayingAgeCriteria:
        if self.minimum > self.maximum:
            msg = "playing_age.minimum must be <= maximum"
            raise ValueError(msg)
        return self


class EthnicityCriteria(BaseModel):
    include_specific_terms: list[str] = Field(default_factory=list)
    include_open_ethnicity: bool = True
    include_unspecified_ethnicity: bool = True


class LocationCriteria(BaseModel):
    home: str
    allowed_terms: list[str] = Field(default_factory=list)
    include_remote: bool = True
    include_self_tape: bool = True
    allow_travel_when_paid: bool = True


class ProjectTypesCriteria(BaseModel):
    include: list[str] = Field(default_factory=list)


class RolesCriteria(BaseModel):
    include_role_types: list[str] = Field(default_factory=list)
    exclude_background_only: bool = True


class CompensationCriteria(BaseModel):
    allow_paid: bool = True
    allow_unpaid: bool = True
    unpaid_priority: Priority = Priority.LOW


class PerformerCriteria(BaseModel):
    age: int = Field(ge=0, le=120)
    playing_age: PlayingAgeCriteria
    gender_terms: list[str] = Field(default_factory=list)
    ethnicity: EthnicityCriteria
    location: LocationCriteria
    project_types: ProjectTypesCriteria
    roles: RolesCriteria
    compensation: CompensationCriteria


class MatchingWeights(BaseModel):
    playing_age: float = 0.15
    gender: float = 0.15
    ethnicity: float = 0.15
    location: float = 0.15
    project_type: float = 0.10
    role_type: float = 0.15
    deadline_active: float = 0.05
    compensation: float = 0.05
    specificity_bonus: float = 0.05


class MatchingCriteria(BaseModel):
    minimum_score: float = Field(default=0.60, ge=0.0, le=1.0)
    high_priority_score: float = Field(default=0.80, ge=0.0, le=1.0)
    weights: MatchingWeights = Field(default_factory=MatchingWeights)


class NotificationCriteria(BaseModel):
    notify_when_no_matches: bool = False
    providers: list[str] = Field(default_factory=lambda: ["email"])


class CriteriaConfig(BaseModel):
    performer: PerformerCriteria
    matching: MatchingCriteria = Field(default_factory=MatchingCriteria)
    notifications: NotificationCriteria = Field(default_factory=NotificationCriteria)


class SourceSelectors(BaseModel):
    listing: str | None = None
    title: str | None = None
    url: str | None = None
    deadline: str | None = None
    role: str | None = None
    role_name: str | None = None
    role_description: str | None = None
    compensation: str | None = None
    location: str | None = None
    project_type: str | None = None
    description: str | None = None


class SourceConfig(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    enabled: bool = True
    adapter: AdapterType
    start_urls: list[HttpUrl] = Field(min_length=1)
    allowed_domains: list[str] = Field(min_length=1)
    selectors: SourceSelectors = Field(default_factory=SourceSelectors)
    requests_per_second: float = Field(default=0.5, gt=0)
    max_pages: int = Field(default=5, ge=1)
    custom_class: str | None = None
    fixture_path: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)

    @field_validator("allowed_domains")
    @classmethod
    def validate_domains(cls, value: list[str]) -> list[str]:
        cleaned = [d.strip().lower() for d in value if d.strip()]
        if not cleaned:
            msg = "allowed_domains must not be empty"
            raise ValueError(msg)
        return cleaned

    @model_validator(mode="after")
    def validate_custom(self) -> SourceConfig:
        if self.adapter == AdapterType.CUSTOM and not self.custom_class:
            msg = f"Source {self.id}: custom adapter requires custom_class"
            raise ValueError(msg)
        return self


class SourcesConfig(BaseModel):
    sources: list[SourceConfig]

    @model_validator(mode="after")
    def validate_unique_ids(self) -> SourcesConfig:
        ids = [s.id for s in self.sources]
        if len(ids) != len(set(ids)):
            duplicates = sorted({i for i in ids if ids.count(i) > 1})
            msg = f"Duplicate source IDs: {duplicates}"
            raise ValueError(msg)
        for source in self.sources:
            for url in source.start_urls:
                host = (urlparse(str(url)).hostname or "").lower()
                if host and not any(
                    host == d or host.endswith(f".{d}") for d in source.allowed_domains
                ):
                    msg = (
                        f"Source {source.id}: start URL host {host!r} "
                        f"not in allowed_domains {source.allowed_domains}"
                    )
                    raise ValueError(msg)
        return self


class ParsedDate(BaseModel):
    original_text: str
    value: date | None = None
    end_value: date | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    expired: bool | None = None


class RoleData(BaseModel):
    role_name: str
    role_type: str | None = None
    description: str | None = None
    playing_age_minimum: int | None = None
    playing_age_maximum: int | None = None
    gender_requirement: str | None = None
    ethnicity_requirement: str | None = None
    language_requirements: list[str] = Field(default_factory=list)
    accent_requirements: list[str] = Field(default_factory=list)
    special_skills: list[str] = Field(default_factory=list)
    nudity_or_intimacy: bool | None = None
    is_background_only: bool = False


class CommercialTerms(BaseModel):
    session_fee: str | None = None
    usage_fee: str | None = None
    buyout: str | None = None
    media: str | None = None
    term: str | None = None
    territory: str | None = None
    exclusivity: str | None = None
    conflicts: str | None = None


class AuditionListing(BaseModel):
    source_id: str
    external_id: str | None = None
    source_url: str
    canonical_url: str
    alternate_urls: list[str] = Field(default_factory=list)
    project_title: str
    production_company: str | None = None
    casting_office: str | None = None
    project_type: str | None = None
    union_status: str | None = None
    location: str | None = None
    local_hire: bool | None = None
    audition_format: str | None = None
    submission_deadline: ParsedDate | None = None
    audition_dates: list[ParsedDate] = Field(default_factory=list)
    callback_dates: list[ParsedDate] = Field(default_factory=list)
    rehearsal_dates: list[ParsedDate] = Field(default_factory=list)
    performance_dates: list[ParsedDate] = Field(default_factory=list)
    compensation: str | None = None
    paid: bool | None = None
    usage_buyout_terms: str | None = None
    conflicts: str | None = None
    submission_requirements: str | None = None
    project_description: str | None = None
    commercial_terms: CommercialTerms | None = None
    roles: list[RoleData] = Field(default_factory=list)
    content_hash: str | None = None
    listing_status: ListingStatus = ListingStatus.NEW
    raw_text: str | None = None


class MatchExplanation(BaseModel):
    matched_criteria: list[str] = Field(default_factory=list)
    failed_criteria: list[str] = Field(default_factory=list)
    ambiguous_criteria: list[str] = Field(default_factory=list)
    summary: str = ""


class MatchResult(BaseModel):
    listing: AuditionListing
    role: RoleData
    score: float
    status: MatchStatus
    priority: Priority
    explanation: MatchExplanation
    evaluated_at: datetime


class DigestItem(BaseModel):
    observation: ListingStatus
    project_title: str
    role_name: str
    project_type: str | None
    production_company: str | None
    location: str | None
    audition_format: str | None
    union_status: str | None
    compensation: str | None
    deadline: str | None
    production_dates: str | None
    match_score: float
    match_explanation: str
    concerns: list[str] = Field(default_factory=list)
    canonical_url: str
    priority: Priority
    commercial_terms: CommercialTerms | None = None


class AuditionDigest(BaseModel):
    scan_run_id: str
    generated_at: datetime
    items: list[DigestItem] = Field(default_factory=list)
    source_failures: list[str] = Field(default_factory=list)
    summary: str = ""


class ScanContext(BaseModel):
    scan_run_id: str
    headed: bool = False
    dry_run: bool = False
    limit: int | None = None
    since: datetime | None = None
    use_fixtures: bool = False
    artifacts_dir: str = "data/artifacts"
    project_root: str = "."
