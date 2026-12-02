# AGENTS.md

Guidance for AI coding assistants and contributors working in this repository (`alrekr/hass-osmund`).

## Project Overview

- **What it is:** Home Assistant Marketplace / HACS custom integration for the Danish electricity provider **Osmund Energi** (domain: `osmund_energi`, Apache-2.0 license).
- **Layout:**
  - `custom_components/osmund_energi/` — integration code, `manifest.json`, `brand/` icons, `services.yaml`, and `translations/{en,da}.json`.
  - `hacs.json` — Marketplace / HACS metadata (`country: "DK"`).
  - `scripts/` — `check_secrets.py`, `smoke_test.py`, `check_openapi.py`.
  - `tests/` — standalone unit tests using `pytest` + minimal HA stubs (no full Home Assistant Core install required).
  - `.github/workflows/` — `ci.yml`, `validate.yaml` (`hacs/action` + `hassfest`), and weekly `openapi-watch.yaml`.

## Hard Security & Privacy Rules

- **Never** print, log, hardcode, or commit an `OSMUND_API_KEY` (`osm_...`), `.env`, or `secrets.yaml`.
- **Never** log `Authorization` headers or Osmund location `label`s (users may name locations after their street address).
- In tests, never write literal strings matching `osm_[A-Za-z0-9_-]{16,}` (construct synthetic tokens dynamically if needed so `scripts/check_secrets.py` stays clean).
- Keep `CONF_API_KEY` redacted in `diagnostics.py` and `OsmundApiClient.__repr__`.
- **No telemetry or analytics:** Never add phone-home telemetry, analytics, crash reporting, or usage metrics. The integration must only communicate with `https://api.osmundenergi.dk`.

## Coding & Architecture Rules

- **No `from __future__ import annotations`** — banned by Ruff (`TID251`) to match Home Assistant Core rules.
- **Keep `api.py` Home-Assistant-agnostic** — accept an injected `aiohttp.ClientSession`, ignore unknown fields (beta API tolerance), branch on structured `Error.code` (never `message`), and preserve `status` / `code` / `request_id` on `OsmundApiError`.
- **Respect Osmund API rate limits** (60/min per key, 120/hr account, 1000/day Danish day):
  - Gate metered fetches with `consumptionThrough` / `ratedThrough` cursors and daily lookbacks.
  - Honor `Retry-After` through the shared `RateLimitGate`.
  - Keep `osmund_energi.get_prices` served from cache (0 API calls) whenever cached.
- **Logging:** Use `logging.getLogger(__name__)`. Deduplicate repeated endpoint `WARNING`s (log first failure as `WARNING`, repeats as `DEBUG`, recovery as `INFO`).
- **Stability:** Do not change existing entity `unique_id`s, device identifiers, or Energy Dashboard statistic IDs (`osmund_energi:<slug>_energy_consumption` / `_energy_cost`) without an explicit migration.

## Home Assistant, Hassfest & Marketplace Rules

- **`manifest.json` key order:** `domain`, `name`, then all remaining keys sorted alphabetically.
- **Translations (`translations/en.json` and `translations/da.json`):**
  - Custom integrations ship `translations/*.json` directly (no `strings.json`).
  - Keep `en.json` and `da.json` in exact key and placeholder parity (enforced by `tests/test_integration.py`).
  - **No literal URLs** in translation strings — pass URLs via `description_placeholders` or `learn_more_url`.
  - **No single quotes around placeholders** (use `{entry_id}`, not `'{entry_id}'`) — `hassfest` rejects them.
- **Documentation (`README.md` and `README.da.md`):**
  - Keep both `README.md` and `README.da.md` updated whenever user-facing features, setup steps, options, or troubleshooting change.
  - Keep GitHub-only sections of `README.md` (Installation, Local Development) wrapped in `<!-- ha-marketplace:exclude-start -->` / `<!-- ha-marketplace:exclude-end -->`.
- **Releases:** Keep `manifest.json` `"version"` aligned with GitHub Release tags (`vX.Y.Z`).

## Osmund OpenAPI Spec Tracking

- Live spec: `https://osmundenergi.dk/docs/osmund-api/openapi.yaml`
- Osmund may make additive changes during beta without bumping `info.version`, so changes are tracked via SHA-256 in `.github/openapi.sha256` (checked weekly by `.github/workflows/openapi-watch.yaml`).
- After reviewing and implementing API changes, refresh the baseline:
  ```sh
  python3 scripts/check_openapi.py --update
  ```

## Verification Before Committing

Run all checks before committing or pushing:

```sh
uv run ruff check .
uv run mypy custom_components/osmund_energi scripts
uv run pytest
python3 scripts/check_secrets.py
```

And confirm GitHub Actions `CI` and `Validate` (`hassfest` + `hacs/action`) pass after pushing.
