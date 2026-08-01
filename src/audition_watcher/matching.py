"""Deterministic audition matching engine."""

from __future__ import annotations

import re
from datetime import UTC, datetime

from audition_watcher.dates import is_confidently_expired
from audition_watcher.schemas import (
    AuditionListing,
    CriteriaConfig,
    MatchExplanation,
    MatchResult,
    MatchStatus,
    Priority,
    RoleData,
)

OPEN_ETHNICITY_TERMS = {
    "open ethnicity",
    "all ethnicities",
    "any ethnicity",
    "all ethnicities welcome",
    "ethnicity open",
    "open to all ethnicities",
    "multicultural",
}

BACKGROUND_TERMS = {
    "background",
    "extra",
    "extras",
    "atmosphere",
    "background only",
    "featured extra",
}

MALE_TERMS = {"man", "male", "boy", "gentleman", "cis male", "male-identifying"}
FEMALE_TERMS = {"woman", "female", "girl", "lady", "female-presenting", "cis female"}


def _contains_any(text: str | None, terms: set[str] | list[str]) -> bool:
    if not text:
        return False
    lowered = text.lower()
    return any(term.lower() in lowered for term in terms)


def _project_type_normalized(value: str | None) -> str | None:
    if not value:
        return None
    lowered = value.lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "theater": "theatre",
        "stage_theatre": "theatre",
        "stage": "theatre",
        "play": "theatre",
        "tv": "television",
        "film": "feature_film",
        "feature": "feature_film",
        "short": "short_film",
        "webseries": "web_series",
        "branded": "branded_content",
        "reading": "staged_reading",
        "stagedreading": "staged_reading",
    }
    return aliases.get(lowered, lowered)


def _infer_theatre_project_type(listing: AuditionListing) -> str | None:
    """Infer stage/musical/workshop when the source omitted a project type."""
    explicit = _project_type_normalized(listing.project_type)
    if explicit:
        return explicit
    blob = " ".join(
        filter(
            None,
            [listing.project_title, listing.project_description, listing.raw_text],
        )
    ).lower()
    if "musical" in blob:
        return "musical"
    if "workshop" in blob:
        return "workshop"
    if "staged reading" in blob or "stage reading" in blob or re.search(r"\breading\b", blob):
        return "staged_reading"
    if any(
        tip in blob
        for tip in (
            "theatre",
            "theater",
            " stage",
            "epa",
            "ecc",
            "equity principal",
            "playwright",
            "on stage",
        )
    ):
        return "theatre"
    return None


def _normalize_role_type(role_type: str | None, description: str | None) -> str | None:
    blob = f"{role_type or ''} {description or ''}".lower()
    mapping = [
        ("understudy", "understudy"),
        ("swing", "swing"),
        ("ensemble", "ensemble"),
        ("guest star", "guest_star"),
        ("guest-star", "guest_star"),
        ("co-star", "co_star"),
        ("costar", "co_star"),
        ("principal", "principal"),
        ("lead", "lead"),
        ("supporting", "supporting"),
        ("featured", "featured"),
        ("recurring", "recurring"),
        ("spokesperson", "spokesperson"),
        ("host", "host"),
        ("voiceover", "voiceover"),
        ("voice-over", "voiceover"),
        ("vo ", "voiceover"),
    ]
    for needle, value in mapping:
        if needle in blob:
            return value
    return role_type.lower().replace(" ", "_").replace("-", "_") if role_type else None


def evaluate_role(
    listing: AuditionListing,
    role: RoleData,
    criteria: CriteriaConfig,
    *,
    now: datetime | None = None,
) -> MatchResult:
    evaluated_at = now or datetime.now(UTC)
    matched: list[str] = []
    failed: list[str] = []
    ambiguous: list[str] = []
    hard_fail = False
    weights = criteria.matching.weights
    score = 0.0
    performer = criteria.performer

    # Expired listing
    if is_confidently_expired(listing.submission_deadline):
        failed.append("submission_deadline_expired")
        hard_fail = True
    elif listing.submission_deadline and listing.submission_deadline.value:
        matched.append("deadline_active")
        score += weights.deadline_active
    else:
        matched.append("deadline_unknown_allowed")
        score += weights.deadline_active * 0.5

    # Background exclusion
    role_blob = " ".join(
        filter(
            None,
            [role.role_name, role.role_type, role.description, listing.project_description],
        )
    ).lower()
    is_background = role.is_background_only or _contains_any(role_blob, BACKGROUND_TERMS)
    if performer.roles.exclude_background_only and is_background:
        # Allow if also clearly a speaking/featured role type
        normalized = _normalize_role_type(role.role_type, role.description)
        if normalized not in {
            "lead",
            "principal",
            "supporting",
            "featured",
            "recurring",
            "guest_star",
            "co_star",
            "spokesperson",
            "host",
            "voiceover",
        }:
            failed.append("background_only_excluded")
            hard_fail = True

    # Playing age
    age_min = role.playing_age_minimum
    age_max = role.playing_age_maximum
    play_min = performer.playing_age.minimum
    play_max = performer.playing_age.maximum
    if age_min is None and age_max is None:
        matched.append("playing_age_unspecified")
        score += weights.playing_age * 0.7
    else:
        low = age_min if age_min is not None else 0
        high = age_max if age_max is not None else 120
        overlap = max(0, min(play_max, high) - max(play_min, low) + 1)
        if overlap > 0:
            matched.append("playing_age_overlap")
            score += weights.playing_age
        else:
            failed.append("playing_age_no_overlap")
            hard_fail = True

    # Gender
    gender_req = (role.gender_requirement or "").lower().strip()
    if not gender_req or gender_req in {"any", "all", "open", "non-binary welcome"}:
        matched.append("gender_open_or_unspecified")
        score += weights.gender * 0.8
    elif _contains_any(gender_req, performer.gender_terms):
        matched.append("gender_match")
        score += weights.gender
    elif _contains_any(gender_req, MALE_TERMS) and not _contains_any(
        gender_req, FEMALE_TERMS | set(performer.gender_terms)
    ):
        failed.append("gender_mismatch")
        hard_fail = True
    else:
        ambiguous.append("gender_unclear")
        score += weights.gender * 0.3

    # Ethnicity
    eth_req = (role.ethnicity_requirement or "").strip()
    eth_lower = eth_req.lower()
    if not eth_req:
        if performer.ethnicity.include_unspecified_ethnicity:
            matched.append("ethnicity_unspecified_allowed")
            score += weights.ethnicity * 0.75
        else:
            failed.append("ethnicity_unspecified_excluded")
            hard_fail = True
    elif any(term in eth_lower for term in OPEN_ETHNICITY_TERMS) or eth_lower in {
        "any",
        "all",
        "open",
    }:
        if performer.ethnicity.include_open_ethnicity:
            matched.append("ethnicity_open")
            score += weights.ethnicity
        else:
            failed.append("ethnicity_open_excluded")
            hard_fail = True
    elif _contains_any(eth_req, performer.ethnicity.include_specific_terms):
        matched.append("ethnicity_specific_match")
        score += weights.ethnicity + weights.specificity_bonus
    else:
        # Specific other ethnicity
        failed.append("ethnicity_specific_mismatch")
        hard_fail = True

    # Location / remote / self-tape — LA theatre focus requires an LA-area signal.
    location_blob = " ".join(
        filter(None, [listing.location, listing.audition_format, listing.project_description])
    ).lower()
    location_ok = False
    has_la = any(term.lower() in location_blob for term in performer.location.allowed_terms)
    if has_la:
        matched.append("location_la_match")
        score += weights.location
        location_ok = True
        if performer.location.include_self_tape and re.search(
            r"self[-\s]?tape|selftape", location_blob
        ):
            matched.append("self_tape_eligible")
    elif performer.location.include_remote and re.search(r"\bremote\b", location_blob):
        matched.append("remote_eligible")
        score += weights.location
        location_ok = True
    elif (
        performer.location.allow_travel_when_paid
        and listing.paid is True
        and bool(location_blob.strip())
    ):
        matched.append("travel_allowed_when_paid")
        score += weights.location * 0.5
        location_ok = True
    if not location_blob.strip():
        failed.append("location_unspecified")
        hard_fail = True
    elif listing.local_hire and not has_la:
        failed.append("local_hire_outside_area")
        hard_fail = True
    elif not location_ok:
        failed.append("location_ineligible")
        hard_fail = True

    # Project type — stage / musical / workshop only
    project_type = _infer_theatre_project_type(listing)
    allowed_types = {
        t for t in (_project_type_normalized(x) for x in performer.project_types.include) if t
    }
    if any(t.lower() == "stage" for t in performer.project_types.include):
        allowed_types.add("theatre")
    if project_type is None:
        failed.append("project_type_unspecified")
        hard_fail = True
    elif project_type in allowed_types or any(
        project_type in t or t in project_type for t in allowed_types
    ):
        matched.append("project_type_match")
        score += weights.project_type
    else:
        failed.append("project_type_mismatch")
        hard_fail = True

    # Role type
    normalized_role = _normalize_role_type(role.role_type, role.description)
    allowed_roles = {r.lower() for r in performer.roles.include_role_types}
    if normalized_role is None:
        # Theatre postings often omit role type; allow with partial credit.
        matched.append("role_type_unspecified")
        score += weights.role_type * 0.5
    elif normalized_role in allowed_roles:
        matched.append("role_type_match")
        score += weights.role_type
    else:
        failed.append("role_type_mismatch")
        hard_fail = True

    # Compensation
    if listing.paid is False:
        if performer.compensation.allow_unpaid:
            matched.append("unpaid_allowed")
            score += weights.compensation * 0.5
        else:
            failed.append("unpaid_excluded")
            hard_fail = True
    elif listing.paid is True:
        if performer.compensation.allow_paid:
            matched.append("paid_allowed")
            score += weights.compensation
        else:
            failed.append("paid_excluded")
            hard_fail = True
    else:
        matched.append("compensation_unspecified")
        score += weights.compensation * 0.5

    # Language / accent ambiguity
    configured_languages: set[str] = set()  # none configured by default
    for lang in role.language_requirements:
        if lang.lower() not in configured_languages and lang.lower() not in {
            "english",
            "american english",
        }:
            ambiguous.append(f"language_required:{lang}")
    for accent in role.accent_requirements:
        ambiguous.append(f"accent_required:{accent}")

    score = min(1.0, max(0.0, score))
    if hard_fail:
        status = MatchStatus.REJECTED
        priority = Priority.LOW
        score = min(score, criteria.matching.minimum_score - 0.01)
    elif ambiguous and score >= criteria.matching.minimum_score:
        status = MatchStatus.AMBIGUOUS
        priority = (
            Priority.HIGH if score >= criteria.matching.high_priority_score else Priority.NORMAL
        )
    elif score >= criteria.matching.minimum_score:
        status = MatchStatus.MATCHED
        if score >= criteria.matching.high_priority_score:
            priority = Priority.HIGH
        elif listing.paid is False and performer.compensation.unpaid_priority == Priority.LOW:
            priority = Priority.LOW
        else:
            priority = Priority.NORMAL
    else:
        status = MatchStatus.REJECTED
        priority = Priority.LOW

    summary_parts = [
        f"score={score:.2f}",
        f"status={status}",
        f"matched={','.join(matched) or 'none'}",
        f"failed={','.join(failed) or 'none'}",
        f"ambiguous={','.join(ambiguous) or 'none'}",
    ]
    explanation = MatchExplanation(
        matched_criteria=matched,
        failed_criteria=failed,
        ambiguous_criteria=ambiguous,
        summary="; ".join(summary_parts),
    )
    return MatchResult(
        listing=listing,
        role=role,
        score=round(score, 4),
        status=status,
        priority=priority,
        explanation=explanation,
        evaluated_at=evaluated_at,
    )


def evaluate_listing(listing: AuditionListing, criteria: CriteriaConfig) -> list[MatchResult]:
    roles = listing.roles or [
        RoleData(role_name="Unspecified Role", description=listing.project_description)
    ]
    return [evaluate_role(listing, role, criteria) for role in roles]
