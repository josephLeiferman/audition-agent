"""Source adapter and scan isolation tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from audition_watcher.config import load_sources, project_root
from audition_watcher.schemas import ScanContext
from audition_watcher.sources import build_source
from audition_watcher.sources.gated import GatedSourceError


@pytest.fixture
def scan_context(tmp_path: Path) -> ScanContext:
    return ScanContext(
        scan_run_id="test123",
        use_fixtures=True,
        project_root=str(project_root()),
        artifacts_dir=str(tmp_path / "artifacts"),
    )


@pytest.mark.asyncio
async def test_example_theatre_fixture_parses_multiple_roles(scan_context: ScanContext) -> None:
    sources = load_sources()
    config = next(s for s in sources.sources if s.id == "example-theatre")
    source = build_source(config, project_root())
    listings = await source.collect(scan_context)
    assert len(listings) == 2
    reading = next(item for item in listings if "Reading" in item.project_title)
    assert len(reading.roles) == 2
    assert reading.submission_deadline is not None
    assert reading.compensation is not None


@pytest.mark.asyncio
async def test_playbill_fixture_detail_roles(scan_context: ScanContext) -> None:
    sources = load_sources()
    config = next(s for s in sources.sources if s.id == "playbill-performer-jobs")
    source = build_source(config, project_root())
    listings = await source.collect(scan_context)
    assert listings
    assert len(listings[0].roles) >= 2


@pytest.mark.asyncio
async def test_mandy_marks_background(scan_context: ScanContext) -> None:
    sources = load_sources()
    config = next(s for s in sources.sources if s.id == "mandy-la")
    source = build_source(config, project_root())
    listings = await source.collect(scan_context)
    extras = next(item for item in listings if "Extras" in item.project_title)
    assert extras.roles[0].is_background_only is True


@pytest.mark.asyncio
async def test_gated_sources_raise(scan_context: ScanContext) -> None:
    sources = load_sources()
    for source_id in ("actors-access-public-la", "casting-networks-la", "backstage-la"):
        config = next(s for s in sources.sources if s.id == source_id)
        source = build_source(config, project_root())
        with pytest.raises(GatedSourceError):
            await source.collect(scan_context)


@pytest.mark.asyncio
async def test_theatre_sources_from_fixtures(scan_context: ScanContext) -> None:
    sources = load_sources()
    for source_id in (
        "east-west-players",
        "center-theatre-group",
        "playground-la",
        "broadwayworld-la",
        "stageagent-la",
    ):
        config = next(s for s in sources.sources if s.id == source_id)
        source = build_source(config, project_root())
        listings = await source.collect(scan_context)
        assert isinstance(listings, list)
        assert len(listings) >= 1
