"""Example theatre source used for fixture-based end-to-end coverage."""

from __future__ import annotations

from pathlib import Path

from audition_watcher.schemas import AuditionListing, ScanContext, SourceConfig
from audition_watcher.sources.generic_static import StaticHtmlSource


class ExampleTheatreSource(StaticHtmlSource):
    """Thin wrapper demonstrating a source-specific adapter entrypoint."""

    def __init__(self, config: SourceConfig, *, project_root: Path) -> None:
        super().__init__(config, project_root=project_root)

    async def collect(self, context: ScanContext) -> list[AuditionListing]:
        return await super().collect(context)
