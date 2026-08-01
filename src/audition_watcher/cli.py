"""Typer CLI for audition-watcher."""

from __future__ import annotations

import asyncio
from typing import Annotated

import typer

from audition_watcher.config import Settings, validate_all_config
from audition_watcher.database import ensure_data_dirs, init_db
from audition_watcher.dates import parse_datetime_flag
from audition_watcher.run_report import format_run_report
from audition_watcher.scanner import get_run, list_matches, run_scan

app = typer.Typer(
    name="audition-watcher",
    help="Personal audition monitoring for LA casting sources.",
    no_args_is_help=True,
)


def _run(coro):
    return asyncio.run(coro)


@app.command("init-db")
def init_db_cmd() -> None:
    """Create database tables."""
    ensure_data_dirs()
    init_db()
    typer.echo("Database initialized.")


@app.command("validate-config")
def validate_config_cmd() -> None:
    """Validate criteria.yaml and sources.yaml."""
    criteria, sources = validate_all_config()
    enabled = sum(1 for s in sources.sources if s.enabled)
    typer.echo(
        f"Config OK: {len(sources.sources)} sources ({enabled} enabled); "
        f"minimum_score={criteria.matching.minimum_score}"
    )


@app.command("scan")
def scan_cmd(
    source: Annotated[str | None, typer.Option("--source", help="Only this source ID")] = None,
    headed: Annotated[bool, typer.Option("--headed", help="Run browser headed")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    limit: Annotated[int | None, typer.Option("--limit")] = None,
    since: Annotated[str | None, typer.Option("--since")] = None,
    minimum_score: Annotated[float | None, typer.Option("--minimum-score")] = None,
    include_unchanged: Annotated[bool, typer.Option("--include-unchanged")] = False,
    use_fixtures: Annotated[
        bool,
        typer.Option("--use-fixtures", help="Prefer saved HTML fixtures when available"),
    ] = False,
) -> None:
    """Collect listings, match, and persist results."""
    since_dt = parse_datetime_flag(since) if since else None
    outcome = _run(
        run_scan(
            source_id=source,
            headed=headed,
            dry_run=dry_run,
            limit=limit,
            since=since_dt,
            minimum_score=minimum_score,
            include_unchanged=include_unchanged,
            use_fixtures=use_fixtures,
            notify=False,
        )
    )
    typer.echo(outcome.report)
    if outcome.failures:
        typer.echo("Source failures:")
        for failure in outcome.failures:
            typer.echo(f"  - {failure}")
    raise typer.Exit(outcome.exit_code)


@app.command("notify")
def notify_cmd(
    minimum_score: Annotated[float | None, typer.Option("--minimum-score")] = None,
    include_unchanged: Annotated[bool, typer.Option("--include-unchanged")] = False,
) -> None:
    """Send a digest for recent unmatched notify candidates by re-scanning with notify."""
    # notify alone reuses scan-and-notify with fixtures disabled; prefer scan-and-notify.
    outcome = _run(
        run_scan(
            minimum_score=minimum_score,
            include_unchanged=include_unchanged,
            notify=True,
            use_fixtures=False,
        )
    )
    typer.echo(outcome.report)
    raise typer.Exit(outcome.exit_code)


@app.command("scan-and-notify")
def scan_and_notify_cmd(
    source: Annotated[str | None, typer.Option("--source")] = None,
    headed: Annotated[bool, typer.Option("--headed")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    limit: Annotated[int | None, typer.Option("--limit")] = None,
    since: Annotated[str | None, typer.Option("--since")] = None,
    minimum_score: Annotated[float | None, typer.Option("--minimum-score")] = None,
    include_unchanged: Annotated[bool, typer.Option("--include-unchanged")] = False,
    use_fixtures: Annotated[bool, typer.Option("--use-fixtures")] = False,
) -> None:
    """Scan all enabled sources and send one consolidated digest."""
    since_dt = parse_datetime_flag(since) if since else None
    outcome = _run(
        run_scan(
            source_id=source,
            headed=headed,
            dry_run=dry_run,
            limit=limit,
            since=since_dt,
            minimum_score=minimum_score,
            include_unchanged=include_unchanged,
            use_fixtures=use_fixtures,
            notify=True,
            settings=Settings(),
        )
    )
    typer.echo(outcome.report)
    if outcome.failures:
        for failure in outcome.failures:
            typer.echo(f"Source failure: {failure}")
    raise typer.Exit(outcome.exit_code)


@app.command("list-matches")
def list_matches_cmd(
    minimum_score: Annotated[float, typer.Option("--minimum-score")] = 0.0,
    since: Annotated[str | None, typer.Option("--since")] = None,
    limit: Annotated[int, typer.Option("--limit")] = 50,
) -> None:
    """List stored match results."""
    since_dt = parse_datetime_flag(since) if since else None
    matches = list_matches(minimum_score=minimum_score, since=since_dt, limit=limit)
    if not matches:
        typer.echo("No matches found.")
        return
    for match in matches:
        typer.echo(
            f"#{match.id} listing={match.listing_id} role={match.role_id} "
            f"score={match.match_score:.2f} status={match.match_status} "
            f"priority={match.priority} obs={match.observation}"
        )


@app.command("show-run")
def show_run_cmd(run_id: str) -> None:
    """Show a scan run report."""
    run = get_run(run_id)
    if run is None:
        typer.echo(f"Run not found: {run_id}")
        raise typer.Exit(1)
    typer.echo(format_run_report(run))


if __name__ == "__main__":
    app()
