"""Initial schema for audition watcher."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sources",
        sa.Column("id", sa.String(length=128), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("adapter_type", sa.String(length=64), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("last_successful_scan", sa.DateTime(timezone=True)),
        sa.Column("last_failure", sa.DateTime(timezone=True)),
        sa.Column("consecutive_failure_count", sa.Integer(), nullable=False),
    )
    op.create_table(
        "scan_runs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("sources_attempted", sa.Integer(), nullable=False),
        sa.Column("sources_succeeded", sa.Integer(), nullable=False),
        sa.Column("sources_failed", sa.Integer(), nullable=False),
        sa.Column("listings_examined", sa.Integer(), nullable=False),
        sa.Column("roles_examined", sa.Integer(), nullable=False),
        sa.Column("new_matches", sa.Integer(), nullable=False),
        sa.Column("updated_matches", sa.Integer(), nullable=False),
        sa.Column("error_summary", sa.Text()),
    )
    op.create_table(
        "scan_locks",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("lock_name", sa.String(length=64), nullable=False, unique=True),
        sa.Column("owner", sa.String(length=128), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "audition_listings",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("source_id", sa.String(length=128), sa.ForeignKey("sources.id"), nullable=False),
        sa.Column("external_id", sa.String(length=255)),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("canonical_url", sa.Text(), nullable=False),
        sa.Column("alternate_urls", sa.JSON()),
        sa.Column("project_title", sa.String(length=512), nullable=False),
        sa.Column("production_company", sa.String(length=255)),
        sa.Column("casting_office", sa.String(length=255)),
        sa.Column("project_type", sa.String(length=128)),
        sa.Column("union_status", sa.String(length=128)),
        sa.Column("location", sa.String(length=255)),
        sa.Column("local_hire", sa.Boolean()),
        sa.Column("audition_format", sa.String(length=128)),
        sa.Column("submission_deadline_text", sa.Text()),
        sa.Column("submission_deadline_date", sa.String(length=32)),
        sa.Column("compensation", sa.Text()),
        sa.Column("paid", sa.Boolean()),
        sa.Column("usage_buyout_terms", sa.Text()),
        sa.Column("conflicts", sa.Text()),
        sa.Column("submission_requirements", sa.Text()),
        sa.Column("project_description", sa.Text()),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("listing_status", sa.String(length=32), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", sa.JSON()),
        sa.UniqueConstraint("source_id", "external_id", name="uq_listing_source_external"),
    )
    op.create_index("ix_audition_listings_source_id", "audition_listings", ["source_id"])
    op.create_index("ix_audition_listings_external_id", "audition_listings", ["external_id"])
    op.create_index("ix_audition_listings_canonical_url", "audition_listings", ["canonical_url"])
    op.create_index("ix_audition_listings_content_hash", "audition_listings", ["content_hash"])
    op.create_index("ix_audition_listings_fingerprint", "audition_listings", ["fingerprint"])

    op.create_table(
        "roles",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "listing_id",
            sa.Integer(),
            sa.ForeignKey("audition_listings.id"),
            nullable=False,
        ),
        sa.Column("role_name", sa.String(length=255), nullable=False),
        sa.Column("role_type", sa.String(length=128)),
        sa.Column("description", sa.Text()),
        sa.Column("playing_age_minimum", sa.Integer()),
        sa.Column("playing_age_maximum", sa.Integer()),
        sa.Column("gender_requirement", sa.String(length=128)),
        sa.Column("ethnicity_requirement", sa.String(length=255)),
        sa.Column("language_requirements", sa.JSON()),
        sa.Column("accent_requirements", sa.JSON()),
        sa.Column("special_skills", sa.JSON()),
        sa.Column("nudity_or_intimacy", sa.Boolean()),
        sa.Column("is_background_only", sa.Boolean(), nullable=False),
        sa.Column("payload", sa.JSON()),
    )
    op.create_index("ix_roles_listing_id", "roles", ["listing_id"])

    op.create_table(
        "match_results",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "listing_id",
            sa.Integer(),
            sa.ForeignKey("audition_listings.id"),
            nullable=False,
        ),
        sa.Column("role_id", sa.Integer(), sa.ForeignKey("roles.id"), nullable=False),
        sa.Column("match_score", sa.Float(), nullable=False),
        sa.Column("match_status", sa.String(length=32), nullable=False),
        sa.Column("matched_criteria", sa.JSON()),
        sa.Column("failed_criteria", sa.JSON()),
        sa.Column("ambiguous_criteria", sa.JSON()),
        sa.Column("explanation", sa.Text()),
        sa.Column("priority", sa.String(length=32), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observation", sa.String(length=32), nullable=False),
        sa.Column("notified", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_match_results_listing_id", "match_results", ["listing_id"])
    op.create_index("ix_match_results_role_id", "match_results", ["role_id"])

    op.create_table(
        "notification_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "listing_id",
            sa.Integer(),
            sa.ForeignKey("audition_listings.id"),
            nullable=False,
        ),
        sa.Column("role_id", sa.Integer(), sa.ForeignKey("roles.id"), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("channel", sa.String(length=64), nullable=False),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivery_status", sa.String(length=32), nullable=False),
        sa.UniqueConstraint(
            "listing_id",
            "role_id",
            "content_hash",
            "channel",
            name="uq_notification_idempotent",
        ),
    )


def downgrade() -> None:
    op.drop_table("notification_events")
    op.drop_table("match_results")
    op.drop_table("roles")
    op.drop_table("audition_listings")
    op.drop_table("scan_locks")
    op.drop_table("scan_runs")
    op.drop_table("sources")
