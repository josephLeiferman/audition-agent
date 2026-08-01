"""Gated casting platforms that are disabled by default."""

from __future__ import annotations

from pathlib import Path

from audition_watcher.schemas import AuditionListing, ScanContext, SourceConfig


class GatedSourceError(RuntimeError):
    """Raised when a gated source is enabled without lawful public access."""


class GatedSource:
    reason = (
        "This source requires authentication, subscription, or otherwise restricts "
        "automated access. It is disabled by default. Do not bypass login, CAPTCHA, "
        "or paywalls."
    )

    def __init__(self, config: SourceConfig, *, project_root: Path) -> None:
        self.config = config
        self.project_root = project_root
        self.source_id = config.id

    async def collect(self, context: ScanContext) -> list[AuditionListing]:
        raise GatedSourceError(f"{self.config.name} ({self.source_id}): {self.reason}")


class ActorsAccessPublicSource(GatedSource):
    reason = (
        "Actors Access public list metadata is insufficient for matching, and full "
        "breakdown details require an account. Automated extraction is not authorized."
    )


class CastingNetworksSource(GatedSource):
    reason = (
        "Casting Networks terms prohibit scraping. Member casting notices require login. "
        "Public Open Calls may be added later only after a lawful access review."
    )


class BackstageSource(GatedSource):
    reason = (
        "Backstage restricts automated access and often requires subscription for "
        "casting detail. Automated extraction is not authorized."
    )
