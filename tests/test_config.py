"""Configuration validation tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from audition_watcher.config import load_criteria, load_sources, validate_all_config
from audition_watcher.schemas import SourcesConfig


def test_default_config_loads() -> None:
    criteria, sources = validate_all_config()
    assert criteria.performer.age == 30
    assert criteria.matching.minimum_score == 0.60
    ids = {s.id for s in sources.sources}
    assert "playbill-performer-jobs" in ids
    assert "actors-access-public-la" in ids
    assert any(s.id == "example-theatre" for s in sources.sources)


def test_reject_duplicate_source_ids(tmp_path: Path) -> None:
    path = tmp_path / "sources.yaml"
    path.write_text(
        """
sources:
  - id: dup
    name: A
    enabled: true
    adapter: static_html
    start_urls: ["https://example.com/a"]
    allowed_domains: ["example.com"]
  - id: dup
    name: B
    enabled: true
    adapter: static_html
    start_urls: ["https://example.com/b"]
    allowed_domains: ["example.com"]
""",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        load_sources(path)


def test_reject_empty_allowed_domains() -> None:
    with pytest.raises(ValidationError):
        SourcesConfig.model_validate(
            {
                "sources": [
                    {
                        "id": "x",
                        "name": "X",
                        "adapter": "static_html",
                        "start_urls": ["https://example.com"],
                        "allowed_domains": [],
                    }
                ]
            }
        )


def test_reject_negative_rate_limit() -> None:
    with pytest.raises(ValidationError):
        SourcesConfig.model_validate(
            {
                "sources": [
                    {
                        "id": "x",
                        "name": "X",
                        "adapter": "static_html",
                        "start_urls": ["https://example.com"],
                        "allowed_domains": ["example.com"],
                        "requests_per_second": -1,
                    }
                ]
            }
        )


def test_criteria_playing_age_range() -> None:
    criteria = load_criteria()
    assert criteria.performer.playing_age.minimum <= criteria.performer.playing_age.maximum
