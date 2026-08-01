"""Source adapter protocol and factory."""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Protocol, runtime_checkable

from audition_watcher.schemas import AdapterType, AuditionListing, ScanContext, SourceConfig
from audition_watcher.sources.generic_playwright import PlaywrightHtmlSource
from audition_watcher.sources.generic_static import StaticHtmlSource


@runtime_checkable
class AuditionSource(Protocol):
    source_id: str

    async def collect(self, context: ScanContext) -> list[AuditionListing]: ...


def _load_custom_class(path: str) -> type:
    module_name, _, class_name = path.partition(":")
    if not module_name or not class_name:
        msg = f"Invalid custom_class path: {path!r} (expected module:Class)"
        raise ValueError(msg)
    module = importlib.import_module(module_name)
    cls = getattr(module, class_name, None)
    if cls is None:
        msg = f"Custom class {class_name!r} not found in {module_name}"
        raise ValueError(msg)
    return cls


def build_source(config: SourceConfig, project_root: Path) -> AuditionSource:
    if config.adapter == AdapterType.STATIC_HTML:
        return StaticHtmlSource(config, project_root=project_root)
    if config.adapter == AdapterType.PLAYWRIGHT:
        return PlaywrightHtmlSource(config, project_root=project_root)
    if config.adapter == AdapterType.CUSTOM:
        assert config.custom_class is not None
        cls = _load_custom_class(config.custom_class)
        return cls(config, project_root=project_root)
    msg = f"Unsupported adapter type: {config.adapter}"
    raise ValueError(msg)


def load_enabled_sources(
    configs: list[SourceConfig],
    project_root: Path,
    *,
    only_source_id: str | None = None,
) -> list[AuditionSource]:
    selected = []
    for config in configs:
        if only_source_id and config.id != only_source_id:
            continue
        if not config.enabled and not only_source_id:
            continue
        selected.append(build_source(config, project_root))
    return selected
