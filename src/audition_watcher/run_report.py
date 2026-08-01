"""Scan run reporting helpers."""

from __future__ import annotations

from audition_watcher.models import ScanRunRecord


def format_run_report(run: ScanRunRecord) -> str:
    lines = [
        f"Scan run: {run.id}",
        f"Status: {run.status}",
        f"Started: {run.started_at.isoformat()}",
        f"Completed: {run.completed_at.isoformat() if run.completed_at else 'n/a'}",
        f"Sources attempted/succeeded/failed: "
        f"{run.sources_attempted}/{run.sources_succeeded}/{run.sources_failed}",
        f"Listings examined: {run.listings_examined}",
        f"Roles examined: {run.roles_examined}",
        f"New matches: {run.new_matches}",
        f"Updated matches: {run.updated_matches}",
    ]
    if run.error_summary:
        lines.append(f"Errors: {run.error_summary}")
    return "\n".join(lines)
