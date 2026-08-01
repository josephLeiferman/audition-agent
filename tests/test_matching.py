"""Matching engine tests."""

from __future__ import annotations

from audition_watcher.config import load_criteria
from audition_watcher.dates import parse_date_text
from audition_watcher.matching import evaluate_role
from audition_watcher.schemas import AuditionListing, MatchStatus, RoleData


def _listing(**kwargs) -> AuditionListing:
    base = {
        "source_id": "test",
        "external_id": "1",
        "source_url": "https://example.com/1",
        "canonical_url": "https://example.com/1",
        "project_title": "Test Project",
        "project_type": "theatre",
        "location": "Los Angeles, CA",
        "paid": True,
        "compensation": "Paid",
        "roles": [],
    }
    base.update(kwargs)
    return AuditionListing(**base)


def test_open_ethnicity_role_matches() -> None:
    criteria = load_criteria()
    role = RoleData(
        role_name="Jordan",
        role_type="supporting",
        description="Female 25-35 open ethnicity",
        playing_age_minimum=25,
        playing_age_maximum=35,
        gender_requirement="female",
        ethnicity_requirement="Any Ethnicity",
    )
    result = evaluate_role(_listing(), role, criteria)
    assert result.status == MatchStatus.MATCHED
    assert result.score >= criteria.matching.minimum_score


def test_asian_specific_role_strongly_matches() -> None:
    criteria = load_criteria()
    role = RoleData(
        role_name="Maya",
        role_type="lead",
        description="Asian woman in her 30s",
        playing_age_minimum=28,
        playing_age_maximum=38,
        gender_requirement="female",
        ethnicity_requirement="Asian American",
    )
    result = evaluate_role(_listing(), role, criteria)
    assert result.status == MatchStatus.MATCHED
    assert result.score >= criteria.matching.high_priority_score


def test_unspecified_ethnicity_remains_eligible() -> None:
    criteria = load_criteria()
    role = RoleData(
        role_name="Ensemble",
        role_type="ensemble",
        gender_requirement="female",
        playing_age_minimum=25,
        playing_age_maximum=40,
        ethnicity_requirement=None,
    )
    result = evaluate_role(_listing(project_type="musical"), role, criteria)
    assert result.status in {MatchStatus.MATCHED, MatchStatus.AMBIGUOUS}
    assert "ethnicity_unspecified_allowed" in result.explanation.matched_criteria


def test_film_and_commercial_rejected() -> None:
    criteria = load_criteria()
    role = RoleData(
        role_name="Lead",
        role_type="lead",
        gender_requirement="female",
        ethnicity_requirement="Asian",
        playing_age_minimum=25,
        playing_age_maximum=40,
    )
    film = evaluate_role(_listing(project_type="feature_film"), role, criteria)
    assert film.status == MatchStatus.REJECTED
    assert "project_type_mismatch" in film.explanation.failed_criteria


def test_incompatible_gender_rejected() -> None:
    criteria = load_criteria()
    role = RoleData(
        role_name="Valjean",
        role_type="lead",
        gender_requirement="male",
        playing_age_minimum=30,
        playing_age_maximum=50,
        ethnicity_requirement="Any Ethnicity",
    )
    result = evaluate_role(_listing(project_type="musical"), role, criteria)
    assert result.status == MatchStatus.REJECTED
    assert "gender_mismatch" in result.explanation.failed_criteria


def test_age_no_overlap_rejected() -> None:
    criteria = load_criteria()
    role = RoleData(
        role_name="Elder",
        role_type="supporting",
        gender_requirement="female",
        playing_age_minimum=45,
        playing_age_maximum=65,
        ethnicity_requirement="open ethnicity",
    )
    result = evaluate_role(_listing(), role, criteria)
    assert result.status == MatchStatus.REJECTED


def test_background_only_excluded() -> None:
    criteria = load_criteria()
    role = RoleData(
        role_name="Extra",
        role_type="background",
        description="Background only non-speaking",
        is_background_only=True,
        gender_requirement="female",
        ethnicity_requirement="any ethnicity",
    )
    result = evaluate_role(_listing(project_type="musical"), role, criteria)
    assert result.status == MatchStatus.REJECTED


def test_expired_listing_rejected() -> None:
    criteria = load_criteria()
    role = RoleData(
        role_name="Lead",
        role_type="lead",
        gender_requirement="female",
        ethnicity_requirement="Asian",
        playing_age_minimum=25,
        playing_age_maximum=40,
    )
    listing = _listing(submission_deadline=parse_date_text("January 1, 2020"))
    result = evaluate_role(listing, role, criteria)
    assert result.status == MatchStatus.REJECTED


def test_korean_fluency_ambiguous() -> None:
    criteria = load_criteria()
    role = RoleData(
        role_name="Sora",
        role_type="supporting",
        gender_requirement="female",
        ethnicity_requirement="Asian",
        playing_age_minimum=25,
        playing_age_maximum=40,
        language_requirements=["Korean"],
    )
    result = evaluate_role(_listing(), role, criteria)
    assert any(
        c.startswith("language_required:Korean") for c in result.explanation.ambiguous_criteria
    )


def test_non_la_location_rejected() -> None:
    criteria = load_criteria()
    role = RoleData(
        role_name="Lead",
        role_type="lead",
        gender_requirement="female",
        ethnicity_requirement="Any Ethnicity",
        playing_age_minimum=25,
        playing_age_maximum=40,
    )
    result = evaluate_role(
        _listing(location="New York, NY", project_type="musical"),
        role,
        criteria,
    )
    assert result.status == MatchStatus.REJECTED
    assert "location_ineligible" in result.explanation.failed_criteria


def test_la_self_tape_theatre_eligible() -> None:
    criteria = load_criteria()
    role = RoleData(
        role_name="Lead",
        role_type="principal",
        gender_requirement="female",
        ethnicity_requirement=None,
        playing_age_minimum=25,
        playing_age_maximum=40,
    )
    result = evaluate_role(
        _listing(
            location="Los Angeles, CA",
            audition_format="self-tape",
            project_type="workshop",
        ),
        role,
        criteria,
    )
    assert result.status in {MatchStatus.MATCHED, MatchStatus.AMBIGUOUS}
    assert "location_la_match" in result.explanation.matched_criteria
