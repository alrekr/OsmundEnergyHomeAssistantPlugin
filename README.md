# Osmund Energi for Home Assistant

*[Læs på dansk](https://github.com/alrekr/hass-osmund/blob/main/README.da.md)*

Unofficial, community-maintained Home Assistant integration for the Danish electricity provider **Osmund Energi**, powered by the official [Osmund Energi API](https://osmundenergi.dk/docs/osmund-api/openapi.yaml).

> [!NOTE]
> This integration is an independent project and is **not affiliated with, endorsed by, or supported by Osmund Energi or os.energy**. The Osmund Energi API is currently in beta and requires **Osmund Plus** on at least one location; endpoints and schemas may change without notice.

<!-- ha-marketplace:exclude-start -->
## Installation

### Quick install (My Home Assistant link)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Marketplace or HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=alrekr&repository=hass-osmund&category=integration)

Click the badge above to open this repository directly in **Home Assistant Marketplace** (2026.11+) or **HACS** (< 2026.11), confirm adding it as a custom repository if prompted, and select **Install** / **Download**.

### Home Assistant Marketplace (2026.11 and newer)

Because this integration is not in the default Marketplace catalog yet, add it from its GitHub link:

1. In Home Assistant, go to **Settings → Marketplace** (if this is your first time, accept the notice about community content).
2. In the upper-right corner, select **Add from link**.
3. If prompted to connect GitHub, follow the on-screen device sign-in steps (a GitHub connection is required by the Marketplace to add custom repositories by link; it only reads public repository information).
4. Under **GitHub link**, enter:
   ```text
   https://github.com/alrekr/hass-osmund
   ```
   *(You can also enter `alrekr/hass-osmund`.)*
5. Select **Add**. If the Marketplace asks for the content type, choose **Integration** under **Type** and select **Add** again.
6. Select **Osmund Energi** in the list, then select **Install** (and confirm the version).
7. Home Assistant usually opens the integration setup flow right away — if not (or if Home Assistant asks for a restart first), restart if prompted and continue to [Configuration](#configuration).

### HACS (Home Assistant 2026.10 and earlier)

1. Open **HACS** in Home Assistant.
2. Open the **⋮** menu in the upper-right corner and select **Custom repositories**.
3. Enter `https://github.com/alrekr/hass-osmund` as the repository, choose **Integration** as the category, and select **Add**.
4. Search for **Osmund Energi**, select **Download**, and restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Features

- **Electricity prices (per location):** Current price (incl./excl. VAT), spot price, combined grid tariff, next interval price, daily min/max/average for today and tomorrow, and `Lowest price time today` timestamp. Supports automatic (`PT15M` / `PT1H` following your meter resolution) or manual resolution via Options, with local quarter-hour transitions using 0 extra API calls.
- **Full price curve action (`osmund_energi.get_prices`):** Returns cached price intervals and cost components (`spot`, `tariff`, `tax`, `supplier`) for `today`, `tomorrow`, or `both`, with 0 extra API calls when cached.
- **Consumption, standby, rated costs & invoices:** Cursor-gated polling (`consumptionThrough` / `ratedThrough`) keeps API usage well within Osmund's rate limits while tracking consumption, monthly standby power, rated daily/monthly costs, and account invoices.
- **Energy Dashboard historical statistics:** Automatically imports delayed hourly (`PT1H`) consumption and daily rated costs into Home Assistant long-term statistics aligned to their exact historical timestamps.
- **Privacy-aware diagnostics & localization:** Always redacts your API key in diagnostics, optionally redacts location labels, and ships with both English and Danish translations.

## Configuration

1. Create a personal API key on [Osmund Energi – My page](https://osmundenergi.dk/min-side#api) under **API access** (starts with `osm_`).
2. Add the integration in Home Assistant:

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=osmund_energi)

Or go to **Settings → Devices & services → Add integration**, search for **Osmund Energi**, and enter your API key. Home Assistant stores the key securely in its internal config entry storage.

### Options & key rotation

- **Options (`Configure`):** Choose electricity price resolution (**Automatic**, **Hourly**, or **Quarter-hourly**) and whether location labels are redacted in diagnostics downloads (recommended if your app label contains a street address).
- **Reconfigure:** Proactively replace your API key before it expires (**Settings → Devices & services → Osmund Energi → ⋮ → Reconfigure**). The integration verifies the new key belongs to the same Osmund account.
- **Reauthentication & expiry warning:** Home Assistant automatically raises a Repair warning when your API key has 30 days or fewer remaining, and prompts you to reauthenticate if the key expires or is revoked.

### Energy Dashboard setup

Consumption data is **not real-time** — meter readings are collected by your local grid company (DSO) and submitted to Energinet's [DataHub](https://en.energinet.dk/energy-data/datahub/) (under Market Regulation D1) before Osmund Energi receives them. Because DataHub deliveries typically arrive **14–43 hours** after each hour (and occasional late readings can arrive several days later), this integration imports historical data directly into Home Assistant external long-term statistics so charts align to the actual hours consumed:

1. Go to **Settings → Dashboards → Energy → Electricity grid → Add consumption**.
2. Select `osmund_energi:<location_id>_energy_consumption` (hourly kWh).
3. Under cost tracking, choose **Use an entity tracking the total costs** and select `osmund_energi:<location_id>_energy_cost` (daily rated DKK incl. subscriptions).

*(Tip: You can find the exact statistic IDs for each location in **Download diagnostics**.)*

## Automation examples

### Start an appliance at the cheapest time today

Trigger directly from the `Lowest price time today` timestamp sensor:

```yaml
alias: "Run dishwasher at cheapest electricity price"
triggers:
  - trigger: time
    at: sensor.home_lowest_price_time_today
actions:
  - action: switch.turn_on
    target:
      entity_id: switch.dishwasher
```

### Fetch tomorrow's full price curve (`osmund_energi.get_prices`)

Read cached hourly or quarter-hourly intervals (0 extra API calls when cached) into a response variable for custom scheduling or notifications:

```yaml
action: osmund_energi.get_prices
data:
  day: both
response_variable: osmund_prices
```

## Privacy

This integration collects **no telemetry, analytics, or usage metrics** of any kind. It communicates solely with Osmund Energi's official API (`https://api.osmundenergi.dk`) using your personal API key stored locally by Home Assistant. Diagnostics and debug logs are only generated locally when you explicitly download them.

## Removing the integration

1. Go to **Settings → Devices & services → Osmund Energi**.
2. Open the **⋮** menu on the integration entry and select **Delete** (this removes the stored API key, entities, and any active expiry repair issue).
3. *(Optional)* Remove the repository in **Settings → Marketplace** (or **HACS**) and revoke the API key on [Osmund Energi – My page](https://osmundenergi.dk/min-side#api).

## Troubleshooting

If something isn't working as expected, please open an issue with:

1. **Diagnostics:** **Settings → Devices & services → Osmund Energi → ⋮ → Download diagnostics** (your API key is automatically redacted).
2. **Debug logs:** Click **Enable debug logging** on the Osmund Energi integration page, wait for a poll or reproduce the issue, then click **Disable debug logging** to download the filtered log file.

Never paste your `osm_...` API key into an issue or forum post.

<!-- ha-marketplace:exclude-start -->
## Local Development

### Keeping your API key out of this repository

Your personal Osmund Energi API key (`osm_...`) must **never** be committed to git:

- Copy [`.env.example`](.env.example) to `.env` (gitignored) or export `OSMUND_API_KEY` in your shell:
  ```sh
  cp .env.example .env
  ```
- Enable the local git pre-commit hook to block accidental commits of `.env` files or `osm_...` keys:
  ```sh
  git config core.hooksPath .githooks
  ```
- GitHub Actions CI also runs `python3 scripts/check_secrets.py` on every push and pull request.

### Running checks & smoke tests

Install dependencies with [`uv`](https://docs.astral.sh/uv/):

```sh
uv sync
uv run ruff check .
uv run mypy custom_components/osmund_energi scripts
uv run pytest
```

Verify your own API key against the live Osmund Energi API (reads `OSMUND_API_KEY` from `.env` or the environment without ever printing it):

```sh
uv run python scripts/smoke_test.py
```

Check whether Osmund's live OpenAPI spec has changed since `.github/openapi.sha256` (also runs weekly in GitHub Actions):

```sh
python3 scripts/check_openapi.py
# After reviewing changes and updating the integration:
python3 scripts/check_openapi.py --update
```
<!-- ha-marketplace:exclude-end -->
