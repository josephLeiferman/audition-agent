# Audition Watcher

Personal audition-monitoring application that periodically searches public casting and audition websites, normalizes listings, matches them against a performer profile, deduplicates results, and sends a digest of new or materially updated opportunities.

Focused on **Los Angeles stage, musicals, and workshops**.

Designed to run locally and via a scheduled Cursor Automation. No GCP/AWS requirement.

## What it does

1. Loads matching criteria and source configuration
2. Collects listings from enabled sources (static HTML, Playwright, or custom adapters)
3. Applies deterministic matching (playing age, gender, ethnicity, location, project/role type, etc.)
4. Deduplicates against SQLite history
5. Sends one consolidated digest via Resend email (optional console/Slack providers remain available)

## Performer profile (default)

- 30-year-old Asian woman based in Los Angeles (playing age 25–40)
- **Stage, musicals, staged readings, and workshops only** (no film/TV/commercial)
- LA-area locations only
- Open to Asian/AAPI-specific roles and open/unspecified ethnicity
- Principal/speaking stage roles preferred; background-only excluded by default

## Installation

Requires Python 3.13+ and [uv](https://github.com/astral-sh/uv).

```bash
uv sync --locked
cp .env.example .env
uv run audition-watcher init-db
uv run audition-watcher validate-config
```

### Playwright setup

```bash
uv run playwright install chromium
```

## Configuration

- [`config/criteria.yaml`](config/criteria.yaml) — performer profile, weights, notification prefs
- [`config/sources.yaml`](config/sources.yaml) — source adapters and enable flags
- `.env` — `DATABASE_URL`, Resend API key, and email from/to

### Sources

| ID | Default | Notes |
|---|---|---|
| `example-theatre` | disabled | Fixture-backed demo adapter only |
| `playbill-performer-jobs` | enabled | Public Playbill jobs |
| `broadwayworld-la` | enabled | Public LA auditions |
| `east-west-players` | enabled | Public casting page |
| `center-theatre-group` | enabled | Public casting page |
| `playground-la` | enabled | Rolling open submissions |
| `mandy-la` | **disabled** | Blocks automated access (403) |
| `stageagent-la` | **disabled** | Cloudflare bot protection; URL is `/opportunities` |
| `actors-access-public-la` | **disabled** | Auth / ToS gated |
| `casting-networks-la` | **disabled** | Auth / ToS gated |
| `backstage-la` | **disabled** | Auth / ToS gated |

## Adding a source

1. Add a YAML entry with unique `id`, `start_urls`, `allowed_domains`, and rate limits
2. Use `static_html` / `playwright` selectors, or `custom` with `custom_class: module:Class`
3. Add a saved HTML fixture and tests
4. Do not bypass login, CAPTCHA, paywalls, or site ToS

## Running a scan

```bash
uv run audition-watcher scan
uv run audition-watcher scan --source example-theatre --use-fixtures
uv run audition-watcher scan-and-notify
uv run audition-watcher list-matches
uv run audition-watcher show-run RUN_ID
```

Useful flags: `--source`, `--headed`, `--dry-run`, `--limit`, `--since`, `--minimum-score`, `--include-unchanged`, `--use-fixtures`.

A single source failure is recorded (artifacts under `data/artifacts/`) and does not fail the whole command when other sources succeed.

## Cursor Automation

Suggested daily automation instruction:

> Run the audition watcher using the documented scheduled command.  
> Do not modify source code, configuration, matching rules, or database migrations during a routine scheduled scan.  
> If one source fails, preserve its diagnostic artifacts, continue processing other sources, and include the failure in the final summary.  
> Do not apply to auditions, submit forms, contact casting personnel, create accounts, bypass access restrictions, or expose secrets.

Scheduled command:

```bash
uv sync --locked
uv run playwright install chromium
uv run audition-watcher validate-config
uv run audition-watcher scan-and-notify
```

See [`AGENTS.md`](AGENTS.md) for agent-oriented repository rules.

## Notifications

Email via Resend is the default. Set in `.env`:

```bash
NOTIFICATION_PROVIDERS=email
RESEND_API_KEY=re_...
NOTIFICATION_EMAIL_FROM=Audition Watcher <onboarding@resend.dev>
NOTIFICATION_EMAIL_TO=joseph.leiferman@gmail.com
```

`NOTIFICATION_EMAIL_FROM` must be a Resend-verified sender (or Resend’s onboarding address while testing). Providers are also listed under `notifications.providers` in `criteria.yaml`.

## Database migrations

SQLite default path: `data/audition_watcher.db` (override with `DATABASE_URL`).

```bash
uv run audition-watcher init-db
uv run alembic upgrade head
```

Runtime DB files are gitignored.

## Testing

Tests use saved HTML fixtures only — no live websites.

```bash
uv run pytest
uv run ruff format --check .
uv run ruff check .
uv run pyright
```

## Troubleshooting

- **Scan lock message** — another scan is running; wait or clear `scan_locks` if a process crashed
- **Source failures** — inspect `data/artifacts/{scan_run_id}/{source_id}/`
- **No notifications** — ensure matches are new/updated and score ≥ `minimum_score`; check `notify_when_no_matches`
- **Gated source error** — AA / Casting Networks / Backstage are disabled by design

## Legal and operational limitations

Scraping must comply with each site’s terms and access rules. This project:

- Does not bypass CAPTCHAs, authentication, or paywalls
- Does not rotate fingerprints to defeat bot protection
- Does not auto-submit forms or apply to roles
- Ships authenticated casting platforms disabled

Review ToS before enabling additional live sources. Prefer public theatre boards and lawfully accessible pages.
