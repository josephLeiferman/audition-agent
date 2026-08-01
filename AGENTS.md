# Audition Watcher — Agent Instructions

## Purpose

Local personal audition monitor for a Los Angeles-based Asian woman performer (playing age 25–40). Focused on **stage, musicals, staged readings, and workshops** in the LA area. Periodically collects public casting listings, applies deterministic matching, deduplicates, and sends a digest of new/updated matches.

## Setup

```bash
uv sync --locked
uv run playwright install chromium
uv run audition-watcher init-db
uv run audition-watcher validate-config
```

## Tests / quality

```bash
uv run ruff format --check .
uv run ruff check .
uv run pyright
uv run pytest
```

## Scheduled command (Cursor Automation)

```bash
uv sync --locked
uv run playwright install chromium
uv run audition-watcher validate-config
uv run audition-watcher scan-and-notify
```

Do **not** modify source code, configuration, matching rules, or database migrations during a routine scheduled scan.

If one source fails, preserve diagnostic artifacts under `data/artifacts/{scan_run_id}/{source_id}/`, continue other sources, and include the failure in the summary.

Do **not** apply to auditions, submit forms, contact casting, create accounts, bypass access restrictions, or expose secrets.

## Architecture

1. Load `config/criteria.yaml` + `config/sources.yaml`
2. Collect listings via source adapters (`static_html`, `playwright`, `custom`)
3. Normalize + content-hash
4. Deterministic matching (no LLM)
5. Dedupe against SQLite
6. Persist scan run
7. Send one digest (Resend email by default)

## Adding a source

1. Add an entry to `config/sources.yaml` with unique `id`, `allowed_domains`, rate limits.
2. Prefer `static_html` or `playwright` with selectors when possible.
3. For site-specific parsing, add `adapter: custom` and implement under `src/audition_watcher/sources/`.
4. Add an HTML fixture under `tests/fixtures/` and cover parsing in `tests/test_sources.py`.
5. Never enable authenticated / ToS-restricted sources without explicit lawful authorization.
6. Do not weaken tests or matching criteria to paper over extraction failures.

## Modifying matching

- Edit weights/thresholds in `config/criteria.yaml` or logic in `matching.py`.
- Keep matching deterministic and explanation-rich.
- Open/unspecified ethnicity must remain eligible unless criteria say otherwise.
- Add/adjust tests in `tests/test_matching.py` for every rule change.

## Gated sources

`actors-access-public-la`, `casting-networks-la`, and `backstage-la` ship `enabled: false`. Enabling them raises a clear error unless a lawful public access path is implemented later.
