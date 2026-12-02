"""Unit tests for translations, diagnostics redaction, and coordinator caching."""

import ast
import importlib
import json
import sys
import types
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parent.parent
INTEGRATION_DIR = REPO_ROOT / "custom_components" / "osmund_energi"


def test_translations_cover_all_sensor_keys_and_selectors() -> None:
    """Ensure every sensor translation_key and selector option is in en.json."""
    translations = json.loads(
        (INTEGRATION_DIR / "translations" / "en.json").read_text(encoding="utf-8")
    )

    sensor_ast = ast.parse(
        (INTEGRATION_DIR / "sensor.py").read_text(encoding="utf-8")
    )
    sensor_keys: set[str] = set()
    for node in ast.walk(sensor_ast):
        if isinstance(node, ast.keyword) and node.arg == "translation_key":
            assert isinstance(node.value, ast.Constant)
            assert isinstance(node.value.value, str)
            sensor_keys.add(node.value.value)

    assert len(sensor_keys) >= 25
    en_sensors = translations["entity"]["sensor"]
    missing = sensor_keys - set(en_sensors)
    assert not missing, f"Missing sensor translations: {missing}"

    # Verify enum states are lowercase and present
    for state in ("active", "upcoming", "pending", "ended"):
        assert state in en_sensors["supply_state"]["state"]
    for state in ("included", "trial", "active", "none"):
        assert state in en_sensors["plus_status"]["state"]
    for state in ("hourly", "quarter_hourly"):
        assert state in en_sensors["meter_resolution"]["state"]

    # Verify selector options match const.py & services.yaml
    selectors = translations["selector"]
    assert set(selectors["price_resolution"]["options"]) == {
        "auto",
        "hourly",
        "quarter_hourly",
    }
    assert set(selectors["service_price_day"]["options"]) == {
        "today",
        "tomorrow",
        "both",
    }
    assert set(selectors["service_price_resolution"]["options"]) == {
        "hourly",
        "quarter_hourly",
    }

    # Verify service translations match services.yaml fields
    svc = translations["services"]["get_prices"]
    assert set(svc["fields"]) == {
        "config_entry_id",
        "location_id",
        "day",
        "resolution",
    }

    # Verify Danish translation has exact structural & placeholder parity with English
    da_translations = json.loads(
        (INTEGRATION_DIR / "translations" / "da.json").read_text(encoding="utf-8")
    )

    def _collect_keys(obj: Any, prefix: str = "") -> set[str]:
        keys: set[str] = set()
        if isinstance(obj, dict):
            for k, v in obj.items():
                path = f"{prefix}.{k}" if prefix else k
                keys.add(path)
                keys |= _collect_keys(v, path)
        return keys

    assert _collect_keys(da_translations) == _collect_keys(translations)
    assert "{api_url}" in da_translations["config"]["step"]["user"]["description"]
    assert "{api_url}" in translations["config"]["step"]["reconfigure"]["description"]
    assert (
        "{api_url}" in da_translations["config"]["step"]["reconfigure"]["description"]
    )

    # Verify every translation_key raised in services.py exists in exceptions
    services_ast = ast.parse(
        (INTEGRATION_DIR / "services.py").read_text(encoding="utf-8")
    )
    svc_exc_keys: set[str] = set()
    for node in ast.walk(services_ast):
        if isinstance(node, ast.keyword) and node.arg == "translation_key":
            assert isinstance(node.value, ast.Constant)
            assert isinstance(node.value.value, str)
            svc_exc_keys.add(node.value.value)
    assert svc_exc_keys
    assert svc_exc_keys <= set(translations["exceptions"])


def _install_minimal_ha_stubs() -> dict[str, types.ModuleType | None]:
    """Install tiny Home Assistant stubs so coordinator & diagnostics can be tested."""
    saved: dict[str, types.ModuleType | None] = {}

    def _register(name: str, attrs: dict[str, Any] | None = None) -> types.ModuleType:
        if name not in saved:
            saved[name] = sys.modules.get(name)
        mod = types.ModuleType(name)
        if attrs:
            for key, val in attrs.items():
                setattr(mod, key, val)
        sys.modules[name] = mod
        return mod

    class _UpdateFailed(Exception):
        pass

    class _ConfigEntryAuthFailed(Exception):
        pass

    class _ConfigEntryNotReady(Exception):
        pass

    class _DataUpdateCoordinator:
        def __class_getitem__(cls, _item: Any) -> type[Any]:
            return cls

        def __init__(
            self,
            hass: Any,
            logger: Any,
            *,
            config_entry: Any = None,
            name: str = "",
            update_interval: timedelta | None = None,
        ) -> None:
            self.hass = hass
            self.logger = logger
            self.config_entry = config_entry
            self.name = name
            self.update_interval = update_interval
            self.data: Any = None
            self.last_update_success = True

        def async_set_updated_data(self, data: Any) -> None:
            self.data = data

        def async_update_listeners(self) -> None:
            return None

    def _redact(data: Any, to_redact: set[str]) -> Any:
        if isinstance(data, dict):
            return {
                k: "**REDACTED**" if k in to_redact else _redact(v, to_redact)
                for k, v in data.items()
            }
        if isinstance(data, list):
            return [_redact(item, to_redact) for item in data]
        return data

    _register("homeassistant")

    class _UnitOfEnergy:
        KILO_WATT_HOUR = "kWh"

    _register(
        "homeassistant.const",
        {"CONF_API_KEY": "api_key", "UnitOfEnergy": _UnitOfEnergy},
    )
    _register(
        "homeassistant.core",
        {"HomeAssistant": object, "callback": lambda fn: fn},
    )
    _register(
        "homeassistant.exceptions",
        {
            "ConfigEntryAuthFailed": _ConfigEntryAuthFailed,
            "ConfigEntryNotReady": _ConfigEntryNotReady,
        },
    )
    class _FakeDeviceRegistry:
        def __init__(self) -> None:
            self.devices: dict[str, Any] = {}
            self.removed: list[str] = []

        def async_remove_device(self, device_id: str) -> None:
            self.removed.append(device_id)
            self.devices.pop(device_id, None)

    dr_mod = _register(
        "homeassistant.helpers.device_registry",
        {
            "DeviceEntry": object,
            "DeviceEntryType": types.SimpleNamespace(SERVICE="service"),
            "DeviceInfo": dict,
            "async_get": lambda hass: getattr(
                hass, "_device_registry", _FakeDeviceRegistry()
            ),
            "async_entries_for_config_entry": lambda reg, entry_id: list(
                reg.devices.values()
            ),
        },
    )
    ir_mod = _register(
        "homeassistant.helpers.issue_registry",
        {
            "IssueSeverity": types.SimpleNamespace(
                WARNING="warning", ERROR="error", CRITICAL="critical"
            ),
            "async_create_issue": lambda *args, **kwargs: None,
            "async_delete_issue": lambda *args, **kwargs: None,
        },
    )
    _register(
        "homeassistant.helpers",
        {"device_registry": dr_mod, "issue_registry": ir_mod},
    )
    _register(
        "homeassistant.helpers.update_coordinator",
        {
            "DataUpdateCoordinator": _DataUpdateCoordinator,
            "UpdateFailed": _UpdateFailed,
        },
    )
    _register("homeassistant.components")
    _register(
        "homeassistant.components.diagnostics",
        {"async_redact_data": _redact},
    )
    _register("homeassistant.util")
    _register(
        "homeassistant.util.dt",
        {
            "DEFAULT_TIME_ZONE": ZoneInfo("UTC"),
            "get_time_zone": lambda tz: ZoneInfo(tz),
            "now": lambda tz=None: datetime.now(tz or ZoneInfo("UTC")),
            "utcnow": lambda: datetime.now(ZoneInfo("UTC")),
        },
    )
    return saved


def _restore_modules(saved: dict[str, types.ModuleType | None]) -> None:
    for name, orig in saved.items():
        if orig is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = orig
    for name in list(sys.modules):
        if name.startswith("osmund_stub_pkg"):
            sys.modules.pop(name, None)


def _load_pkg_modules(*module_names: str) -> dict[str, types.ModuleType]:
    """Load integration modules under an isolated package name."""
    pkg_name = "osmund_stub_pkg"
    pkg = types.ModuleType(pkg_name)
    pkg.__path__ = [str(INTEGRATION_DIR)]
    # Minimal placeholder for `from . import OsmundConfigEntry`
    pkg.OsmundConfigEntry = Any  # type: ignore[attr-defined]
    sys.modules[pkg_name] = pkg

    loaded: dict[str, types.ModuleType] = {}
    for mod_name in module_names:
        full_name = f"{pkg_name}.{mod_name}"
        spec = importlib.util.spec_from_file_location(
            full_name, INTEGRATION_DIR / f"{mod_name}.py"
        )
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        sys.modules[full_name] = mod
        spec.loader.exec_module(mod)
        loaded[mod_name] = mod
    return loaded


async def test_diagnostics_redacts_api_key_and_optional_labels() -> None:
    """Verify diagnostics always redacts api_key and honors label redaction option."""
    saved = _install_minimal_ha_stubs()
    try:
        mods = _load_pkg_modules(
            "const", "api", "statistics", "coordinator", "diagnostics"
        )
        api = mods["api"]
        coord = mods["coordinator"]
        diag = mods["diagnostics"]

        loc = api.Location.from_dict(
            {
                "id": "loc-1",
                "label": "My Secret Street 42",
                "priceArea": "DK1",
                "state": "active",
                "plan": "osmund_rolig",
                "apiAccess": "open",
                "plus": {"status": "included", "trialEndsOn": None, "endsOn": None},
                "consumptionThrough": "2026-11-20T00:00:00+01:00",
                "meterResolution": "PT15M",
                "ratedThrough": "2026-11-19",
            }
        )
        key_details = api.KeyDetails(
            name="Home Assistant",
            prefix="osm_12345678",
            scopes=("prices:read", "consumption:read", "costs:read", "labels:read"),
            expires_at="2027-11-16T09:12:00+01:00",
        )

        @dataclass
        class _FakeClient:
            last_rate_limit: Any = api.RateLimitInfo(limit=60, remaining=58, reset=40)

        @dataclass
        class _FakeCoordinator:
            data: Any
            last_update_success: bool = True

        @dataclass
        class _FakeRuntime:
            client: Any
            key_details: Any
            rate_limit_gate: Any
            account_coordinator: Any
            price_coordinator: Any

        @dataclass
        class _FakeEntry:
            title: str
            data: dict[str, Any]
            options: dict[str, Any]
            runtime_data: Any

        secret_key = "osm_" + "do_not_expose_this_secret"
        runtime = _FakeRuntime(
            client=_FakeClient(),
            key_details=key_details,
            rate_limit_gate=coord.RateLimitGate(),
            account_coordinator=_FakeCoordinator(
                data=coord.AccountData(
                    key_details=key_details, locations={"loc-1": loc}
                )
            ),
            price_coordinator=_FakeCoordinator(data={}),
        )

        # Redact labels = True (default)
        entry_redacted = _FakeEntry(
            title="Osmund Energi (HA)",
            data={"api_key": secret_key},
            options={"redact_location_labels": True, "price_resolution": "auto"},
            runtime_data=runtime,
        )
        out_redacted = await diag.async_get_config_entry_diagnostics(
            None, entry_redacted
        )
        assert out_redacted["entry"]["data"]["api_key"] == "**REDACTED**"
        assert out_redacted["locations"][0]["label"] == "**REDACTED**"
        assert secret_key not in json.dumps(out_redacted)
        assert "My Secret Street 42" not in json.dumps(out_redacted)

        # Redact labels = False
        entry_visible = _FakeEntry(
            title="Osmund Energi (HA)",
            data={"api_key": secret_key},
            options={"redact_location_labels": False, "price_resolution": "auto"},
            runtime_data=runtime,
        )
        out_visible = await diag.async_get_config_entry_diagnostics(None, entry_visible)
        assert out_visible["entry"]["data"]["api_key"] == "**REDACTED**"
        assert out_visible["locations"][0]["label"] == "My Secret Street 42"
        assert secret_key not in json.dumps(out_visible)
    finally:
        _restore_modules(saved)


async def test_price_coordinator_cache_and_zero_call_service() -> None:
    """Verify price coordinator caches days and serves get_prices without API calls."""
    saved = _install_minimal_ha_stubs()
    try:
        mods = _load_pkg_modules("const", "api", "statistics", "coordinator")
        api = mods["api"]
        coord = mods["coordinator"]

        # Fix Danish time to 14:00 so both today & tomorrow are polled once
        fixed_dk = datetime(2026, 11, 21, 14, 0, tzinfo=ZoneInfo("Europe/Copenhagen"))
        coord.danish_now = lambda: fixed_dk

        loc = api.Location.from_dict(
            {
                "id": "loc-1",
                "label": "Hjem",
                "priceArea": "DK1",
                "state": "active",
                "plan": "osmund_rolig",
                "apiAccess": "open",
                "plus": {"status": "included", "trialEndsOn": None, "endsOn": None},
                "consumptionThrough": None,
                "meterResolution": "PT15M",
                "ratedThrough": None,
            }
        )
        key_details = api.KeyDetails(
            name="HA",
            prefix="osm_abc",
            scopes=("prices:read",),
            expires_at="2027-11-16T09:12:00+01:00",
        )

        class _FakeClient:
            def __init__(self) -> None:
                self.price_calls: list[tuple[str, str | None, str]] = []

            async def async_get_prices(
                self,
                location_id: str,
                *,
                date: str | None = None,
                resolution: str = "PT1H",
            ) -> Any:
                self.price_calls.append((location_id, date, resolution))
                return api.PriceDay.from_dict(
                    {
                        "locationId": location_id,
                        "date": date or "2026-11-21",
                        "resolution": resolution,
                        "priceArea": "DK1",
                        "currency": "DKK",
                        "unit": "kr/kWh",
                        "complete": True,
                        "reason": None,
                        "intervals": [
                            {
                                "start": f"{date}T00:00:00+01:00",
                                "end": f"{date}T00:15:00+01:00",
                                "spot": 0.4,
                                "totalExVat": 0.8,
                                "totalIncVat": 1.0,
                                "components": [],
                            }
                        ],
                    }
                )

        @dataclass
        class _FakeAcctCoord:
            key_details: Any
            open_locations: list[Any]

        @dataclass
        class _FakeEntry:
            options: dict[str, Any]

        client = _FakeClient()
        price_coord = coord.OsmundPriceCoordinator(
            hass=None,
            config_entry=_FakeEntry(options={"price_resolution": "auto"}),
            client=client,
            account_coordinator=_FakeAcctCoord(
                key_details=key_details, open_locations=[loc]
            ),
            rate_limit_gate=coord.RateLimitGate(),
        )

        # First poll: fetches today + tomorrow in PT15M (auto -> meterResolution)
        data = await price_coord._async_update_data()
        price_coord.data = data
        assert len(client.price_calls) == 2
        assert client.price_calls == [
            ("loc-1", "2026-11-21", "PT15M"),
            ("loc-1", "2026-11-22", "PT15M"),
        ]

        # Second poll on same afternoon: 0 API calls (both days complete!)
        await price_coord._async_update_data()
        assert len(client.price_calls) == 2

        # Service call for today & tomorrow at configured resolution: 0 API calls!
        res, days = await price_coord.async_get_prices_for_service(loc, "both")
        assert res == "PT15M"
        assert set(days) == {"2026-11-21", "2026-11-22"}
        assert len(client.price_calls) == 2

        # Service call requesting alternate resolution (PT1H): 1 API call, then cached!
        res_h, days_h = await price_coord.async_get_prices_for_service(
            loc, "today", requested_resolution="PT1H"
        )
        assert res_h == "PT1H"
        assert "2026-11-21" in days_h
        assert len(client.price_calls) == 3

        await price_coord.async_get_prices_for_service(
            loc, "today", requested_resolution="PT1H"
        )
        assert len(client.price_calls) == 3

        # Midnight rollover promotes tomorrow -> today with 0 API calls
        midnight_dk = datetime(
            2026, 11, 22, 0, 0, 1, tzinfo=ZoneInfo("Europe/Copenhagen")
        )
        assert price_coord.promote_tomorrow_if_midnight(midnight_dk) is True
        assert price_coord.data["loc-1"].today.date == "2026-11-22"
        assert price_coord.data["loc-1"].tomorrow is None
        assert len(client.price_calls) == 3
    finally:
        _restore_modules(saved)


async def test_account_coordinator_cursor_gating() -> None:
    """Verify consumption/costs only re-fetch when cursors advance or day changes."""
    saved = _install_minimal_ha_stubs()
    try:
        mods = _load_pkg_modules("const", "api", "statistics", "coordinator")
        api = mods["api"]
        coord = mods["coordinator"]

        fixed_dk = datetime(2026, 11, 21, 10, 0, tzinfo=ZoneInfo("Europe/Copenhagen"))
        coord.danish_now = lambda: fixed_dk

        class _FakeClient:
            def __init__(self) -> None:
                self.consumption_through = "2026-11-20T00:00:00+01:00"
                self.rated_through = "2026-11-19"
                self.counts = {
                    "locations": 0,
                    "consumption": 0,
                    "standby": 0,
                    "rated_cost": 0,
                    "invoices": 0,
                }

            async def async_list_locations(self) -> list[Any]:
                self.counts["locations"] += 1
                return [
                    api.Location.from_dict(
                        {
                            "id": "loc-1",
                            "label": "Hjem",
                            "priceArea": "DK1",
                            "state": "active",
                            "plan": "osmund_rolig",
                            "apiAccess": "open",
                            "plus": {
                                "status": "included",
                                "trialEndsOn": None,
                                "endsOn": None,
                            },
                            "consumptionThrough": self.consumption_through,
                            "meterResolution": "PT15M",
                            "ratedThrough": self.rated_through,
                        }
                    )
                ]

            async def async_get_consumption(self, *args: Any, **kwargs: Any) -> Any:
                self.counts["consumption"] += 1
                return api.Consumption.from_dict(
                    {
                        "locationId": "loc-1",
                        "resolution": "P1D",
                        "from": "2026-11-01",
                        "to": "2026-11-21",
                        "unit": "kWh",
                        "totalKwh": 100.0,
                        "values": [],
                    }
                )

            async def async_get_standby(self, *args: Any, **kwargs: Any) -> Any:
                self.counts["standby"] += 1
                return api.Standby.from_dict(
                    {"locationId": "loc-1", "unit": "kW", "months": []}
                )

            async def async_get_rated_cost(self, *args: Any, **kwargs: Any) -> Any:
                self.counts["rated_cost"] += 1
                return api.RatedCost.from_dict(
                    {
                        "locationId": "loc-1",
                        "month": "2026-11",
                        "currency": "DKK",
                        "complete": False,
                        "missingDays": [],
                        "daysInMonth": 30,
                        "daysWithData": 1,
                        "totalKwh": 10.0,
                        "total": {"exVat": 10.0, "incVat": 12.5},
                        "subscriptions": {"exVat": 2.0, "incVat": 2.5},
                        "totalWithSubscriptions": {"exVat": 12.0, "incVat": 15.0},
                        "subscriptionsComplete": True,
                        "days": [
                            {
                                "date": "2026-11-19",
                                "kwh": 10.0,
                                "exVat": 10.0,
                                "incVat": 12.5,
                                "subscriptions": {"exVat": 2.0, "incVat": 2.5},
                                "totalWithSubscriptions": {
                                    "exVat": 12.0,
                                    "incVat": 15.0,
                                },
                                "components": [],
                            }
                        ],
                    }
                )

            async def async_list_invoices(self, *args: Any, **kwargs: Any) -> Any:
                self.counts["invoices"] += 1
                return api.InvoiceList.from_dict(
                    {"page": 1, "perPage": 25, "hasMore": False, "invoices": []}
                )

        key_details = api.KeyDetails(
            name="HA",
            prefix="osm_abc",
            scopes=("prices:read", "consumption:read", "costs:read"),
            expires_at="2027-11-16T09:12:00+01:00",
        )
        client = _FakeClient()
        acct = coord.OsmundAccountCoordinator(
            hass=None,
            config_entry=None,
            client=client,
            key_details=key_details,
            rate_limit_gate=coord.RateLimitGate(),
        )

        # First poll: fetches everything once
        await acct._async_update_data()
        assert client.counts == {
            "locations": 1,
            "consumption": 1,
            "standby": 1,
            "rated_cost": 1,
            "invoices": 1,
        }

        # Second poll (unchanged cursors, same day): ONLY /locations called!
        await acct._async_update_data()
        assert client.counts == {
            "locations": 2,
            "consumption": 1,
            "standby": 1,
            "rated_cost": 1,
            "invoices": 1,
        }

        # Cursor moves for consumption only: ONLY /locations + /consumption called!
        client.consumption_through = "2026-11-20T12:00:00+01:00"
        await acct._async_update_data()
        assert client.counts == {
            "locations": 3,
            "consumption": 2,
            "standby": 1,
            "rated_cost": 1,
            "invoices": 1,
        }
    finally:
        _restore_modules(saved)


def test_statistics_slug_window_and_cumulative_sums() -> None:
    """Verify Energy Dashboard external statistics helpers, DST, and anchor sums."""
    saved = _install_minimal_ha_stubs()
    try:
        mods = _load_pkg_modules("const", "api", "statistics")
        api = mods["api"]
        stats = mods["statistics"]
        cph = ZoneInfo("Europe/Copenhagen")

        loc_id = "01a1faca-3a2e-7407-a556-559f006e2f31"
        assert (
            stats.consumption_statistic_id(loc_id)
            == "osmund_energi:01a1faca_3a2e_7407_a556_559f006e2f31_energy_consumption"
        )
        assert (
            stats.cost_statistic_id(loc_id)
            == "osmund_energi:01a1faca_3a2e_7407_a556_559f006e2f31_energy_cost"
        )

        # Initial backfill window (30 days) vs incremental 5-day lookback
        assert stats.compute_hourly_consumption_window(
            date(2026, 11, 22), None, cph
        ) == (date(2026, 10, 23), date(2026, 11, 22))
        assert stats.compute_hourly_consumption_window(
            date(2026, 11, 22),
            datetime(2026, 11, 20, 22, 0, tzinfo=UTC),
            cph,
        ) == (date(2026, 11, 15), date(2026, 11, 22))

        # DST fall-back day (2026-10-25): 02:00+02:00 and 02:00+01:00 are distinct UTC
        values = [
            api.ConsumptionValue.from_dict(
                {
                    "start": "2026-10-25T01:00:00+02:00",
                    "end": "2026-10-25T02:00:00+02:00",
                    "kwh": 1.0,
                }
            ),
            api.ConsumptionValue.from_dict(
                {
                    "start": "2026-10-25T02:00:00+02:00",
                    "end": "2026-10-25T02:00:00+01:00",
                    "kwh": 1.5,
                }
            ),
            api.ConsumptionValue.from_dict(
                {
                    "start": "2026-10-25T02:00:00+01:00",
                    "end": "2026-10-25T03:00:00+01:00",
                    "kwh": 2.0,
                }
            ),
        ]
        # Anchor at 23:00Z excludes the first reading (01:00+02:00 == 23:00Z)
        rows = stats.build_consumption_statistics(
            values,
            anchor_start_utc=datetime(2026, 10, 24, 23, 0, tzinfo=UTC),
            anchor_sum=10.0,
        )
        assert len(rows) == 2
        assert rows[0]["start"] == datetime(2026, 10, 25, 0, 0, tzinfo=UTC)
        assert rows[0]["sum"] == 11.5
        assert rows[1]["start"] == datetime(2026, 10, 25, 1, 0, tzinfo=UTC)
        assert rows[1]["sum"] == 13.5

        # Daily rated cost statistics placed at Danish midnight -> UTC top-of-hour
        cost_days = [
            api.RatedCostDay.from_dict(
                {
                    "date": "2026-11-21",
                    "kwh": 12.0,
                    "exVat": 16.0,
                    "incVat": 20.0,
                    "subscriptions": {"exVat": 3.0, "incVat": 3.75},
                    "totalWithSubscriptions": {"exVat": 19.0, "incVat": 23.75},
                    "components": [],
                }
            ),
            api.RatedCostDay.from_dict(
                {
                    "date": "2026-11-22",
                    "kwh": 10.0,
                    "exVat": 14.0,
                    "incVat": 17.5,
                    "subscriptions": {"exVat": 3.0, "incVat": 3.75},
                    "totalWithSubscriptions": {"exVat": 17.0, "incVat": 21.25},
                    "components": [],
                }
            ),
        ]
        cost_rows = stats.build_cost_statistics(
            cost_days,
            anchor_start_utc=None,
            anchor_sum=0.0,
            tz=cph,
        )
        assert len(cost_rows) == 2
        assert cost_rows[0]["start"] == datetime(2026, 11, 20, 23, 0, tzinfo=UTC)
        assert cost_rows[0]["state"] == 23.75
        assert cost_rows[0]["sum"] == 23.75
        assert cost_rows[1]["start"] == datetime(2026, 11, 21, 23, 0, tzinfo=UTC)
        assert cost_rows[1]["sum"] == 45.0
    finally:
        _restore_modules(saved)


def test_brand_icons_present_and_valid_png() -> None:
    """Verify HACS brand icons exist with exact 256x256 and 512x512 PNG headers."""
    import struct

    for filename, expected_size in (("icon.png", 256), ("icon@2x.png", 512)):
        path = INTEGRATION_DIR / "brand" / filename
        data = path.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        width, height = struct.unpack(">II", data[16:24])
        assert (width, height) == (expected_size, expected_size)


async def test_config_flow_account_id_reauth_and_reconfigure() -> None:
    """Verify user, reauth, and reconfigure flows enforce account.id ownership."""
    import pytest

    saved = _install_minimal_ha_stubs()
    try:
        for mod_name in (
            "voluptuous",
            "homeassistant.config_entries",
            "homeassistant.helpers.aiohttp_client",
            "homeassistant.helpers.selector",
        ):
            if mod_name not in saved:
                saved[mod_name] = sys.modules.get(mod_name)

        class _AbortFlow(Exception):
            def __init__(self, reason: str) -> None:
                super().__init__(reason)
                self.reason = reason

        class _StubConfigFlow:
            def __init_subclass__(cls, *, domain: str = "", **kwargs: Any) -> None:
                super().__init_subclass__(**kwargs)

            def __init__(self) -> None:
                self.hass = None
                self._unique_id: str | None = None
                self._configured_ids: set[str] = set()
                self._target_entry: Any = None

            async def async_set_unique_id(self, unique_id: str | None) -> None:
                self._unique_id = unique_id

            def _abort_if_unique_id_configured(self) -> None:
                if self._unique_id in self._configured_ids:
                    raise _AbortFlow("already_configured")

            def _abort_if_unique_id_mismatch(self, *, reason: str) -> None:
                if self._unique_id != self._target_entry.unique_id:
                    raise _AbortFlow(reason)

            def _get_reauth_entry(self) -> Any:
                return self._target_entry

            def _get_reconfigure_entry(self) -> Any:
                return self._target_entry

            def async_create_entry(
                self, *, title: str, data: dict[str, Any], options: dict[str, Any]
            ) -> dict[str, Any]:
                return {
                    "type": "create_entry",
                    "title": title,
                    "data": data,
                    "options": options,
                    "unique_id": self._unique_id,
                }

            def async_update_reload_and_abort(
                self,
                entry: Any,
                *,
                unique_id: str | None = None,
                data_updates: dict[str, Any] | None = None,
            ) -> dict[str, Any]:
                return {
                    "type": "abort",
                    "entry": entry,
                    "unique_id": unique_id,
                    "data_updates": data_updates,
                }

            def async_show_form(self, **kwargs: Any) -> dict[str, Any]:
                return {"type": "form", **kwargs}

        class _StubOptionsFlow:
            pass

        vol_mod = types.ModuleType("voluptuous")
        vol_mod.Schema = lambda schema: schema  # type: ignore[attr-defined]
        vol_mod.Required = lambda key, default=None: key  # type: ignore[attr-defined]
        vol_mod.Optional = lambda key, default=None: key  # type: ignore[attr-defined]
        sys.modules["voluptuous"] = vol_mod

        ce_mod = types.ModuleType("homeassistant.config_entries")
        ce_mod.ConfigEntry = object  # type: ignore[attr-defined]
        ce_mod.ConfigFlow = _StubConfigFlow  # type: ignore[attr-defined]
        ce_mod.ConfigFlowResult = dict  # type: ignore[attr-defined]
        ce_mod.OptionsFlow = _StubOptionsFlow  # type: ignore[attr-defined]
        sys.modules["homeassistant.config_entries"] = ce_mod

        aio_mod = types.ModuleType("homeassistant.helpers.aiohttp_client")
        aio_mod.async_get_clientsession = lambda hass: None  # type: ignore[attr-defined]
        sys.modules["homeassistant.helpers.aiohttp_client"] = aio_mod

        sel_mod = types.ModuleType("homeassistant.helpers.selector")
        sel_mod.BooleanSelector = lambda *a, **kw: None  # type: ignore[attr-defined]
        sel_mod.SelectSelector = lambda *a, **kw: None  # type: ignore[attr-defined]
        sel_mod.SelectSelectorConfig = lambda *a, **kw: None  # type: ignore[attr-defined]
        sel_mod.SelectSelectorMode = types.SimpleNamespace(DROPDOWN="dropdown")  # type: ignore[attr-defined]
        sel_mod.TextSelector = lambda *a, **kw: None  # type: ignore[attr-defined]
        sel_mod.TextSelectorConfig = lambda *a, **kw: None  # type: ignore[attr-defined]
        sel_mod.TextSelectorType = types.SimpleNamespace(PASSWORD="password")  # type: ignore[attr-defined]
        sys.modules["homeassistant.helpers.selector"] = sel_mod

        mods = _load_pkg_modules("const", "api", "config_flow")
        api = mods["api"]
        cf = mods["config_flow"]

        open_loc = api.Location.from_dict(
            {
                "id": "loc-1",
                "label": "Hjem",
                "priceArea": "DK1",
                "state": "active",
                "plan": "osmund_rolig",
                "apiAccess": "open",
                "plus": {"status": "included", "trialEndsOn": None, "endsOn": None},
                "consumptionThrough": None,
                "meterResolution": "PT1H",
                "ratedThrough": None,
            }
        )
        acct_a_key1 = api.KeyDetails(
            name="Key 1",
            prefix="osm_first111",
            scopes=("prices:read",),
            expires_at="2027-11-16T09:12:00+01:00",
            account_id="94d922d1-fcc9-5571-b97c-e7e7d1aca4c7",
        )
        acct_a_key2 = api.KeyDetails(
            name="Key 2",
            prefix="osm_second22",
            scopes=("prices:read",),
            expires_at="2028-01-01T00:00:00+01:00",
            account_id="94d922d1-fcc9-5571-b97c-e7e7d1aca4c7",
        )
        acct_b_key = api.KeyDetails(
            name="Other Account",
            prefix="osm_other333",
            scopes=("prices:read",),
            expires_at="2028-01-01T00:00:00+01:00",
            account_id="11111111-2222-3333-4444-555555555555",
        )

        # 1. Initial user step sets unique_id to account.id
        flow = cf.OsmundEnergiConfigFlow()

        async def _val_a1(_key: str) -> tuple[Any, list[Any]]:
            return acct_a_key1, [open_loc]

        flow._async_validate_api_key = _val_a1
        res = await flow.async_step_user({"api_key": "osm_dummy_key_1"})
        assert res["type"] == "create_entry"
        assert res["unique_id"] == "94d922d1-fcc9-5571-b97c-e7e7d1aca4c7"

        # 2. Second key for the SAME account aborts with already_configured
        flow._configured_ids.add("94d922d1-fcc9-5571-b97c-e7e7d1aca4c7")

        async def _val_a2(_key: str) -> tuple[Any, list[Any]]:
            return acct_a_key2, [open_loc]

        flow._async_validate_api_key = _val_a2
        with pytest.raises(_AbortFlow) as exc_info:
            await flow.async_step_user({"api_key": "osm_dummy_key_2"})
        assert exc_info.value.reason == "already_configured"

        # 3. Reauth with same account succeeds
        entry_a = types.SimpleNamespace(
            entry_id="e1", unique_id="94d922d1-fcc9-5571-b97c-e7e7d1aca4c7"
        )
        flow._target_entry = entry_a
        reauth_ok = await flow.async_step_reauth_confirm({"api_key": "osm_dummy_key_2"})
        assert reauth_ok["unique_id"] == "94d922d1-fcc9-5571-b97c-e7e7d1aca4c7"
        assert reauth_ok["data_updates"] == {"api_key": "osm_dummy_key_2"}

        # 4. Reauth with DIFFERENT account aborts with wrong_account
        async def _val_b(_key: str) -> tuple[Any, list[Any]]:
            return acct_b_key, [open_loc]

        flow._async_validate_api_key = _val_b
        with pytest.raises(_AbortFlow) as exc_info:
            await flow.async_step_reauth_confirm({"api_key": "osm_dummy_key_b"})
        assert exc_info.value.reason == "wrong_account"

        # 5. Reauth on a legacy osm_ prefix entry upgrades cleanly to account.id
        legacy_entry = types.SimpleNamespace(entry_id="e-old", unique_id="osm_oldkey12")
        flow._target_entry = legacy_entry
        flow._async_validate_api_key = _val_a2
        reauth_legacy = await flow.async_step_reauth_confirm(
            {"api_key": "osm_dummy_key_2"}
        )
        assert reauth_legacy["unique_id"] == "94d922d1-fcc9-5571-b97c-e7e7d1aca4c7"

        # 6. Reconfigure rotates key for same account and rejects wrong account
        flow._target_entry = entry_a
        flow._async_validate_api_key = _val_a2
        reconf_ok = await flow.async_step_reconfigure({"api_key": "osm_dummy_key_2"})
        assert reconf_ok["data_updates"] == {"api_key": "osm_dummy_key_2"}

        flow._async_validate_api_key = _val_b
        with pytest.raises(_AbortFlow) as exc_info:
            await flow.async_step_reconfigure({"api_key": "osm_dummy_key_b"})
        assert exc_info.value.reason == "wrong_account"
    finally:
        _restore_modules(saved)


async def test_setup_entry_migrates_legacy_prefix_unique_id() -> None:
    """Verify async_setup_entry migrates legacy osm_ unique_id to account.id."""
    saved = _install_minimal_ha_stubs()
    try:
        for mod_name in (
            "homeassistant.config_entries",
            "homeassistant.helpers.aiohttp_client",
            "homeassistant.helpers.config_validation",
            "homeassistant.helpers.typing",
        ):
            if mod_name not in saved:
                saved[mod_name] = sys.modules.get(mod_name)

        class _StubConfigEntry:
            def __class_getitem__(cls, _item: Any) -> type[Any]:
                return cls

        ce_mod = types.ModuleType("homeassistant.config_entries")
        ce_mod.ConfigEntry = _StubConfigEntry  # type: ignore[attr-defined]
        sys.modules["homeassistant.config_entries"] = ce_mod

        sys.modules["homeassistant.const"].Platform = types.SimpleNamespace(  # type: ignore[attr-defined]
            SENSOR="sensor"
        )

        aio_mod = types.ModuleType("homeassistant.helpers.aiohttp_client")
        aio_mod.async_get_clientsession = lambda hass: None  # type: ignore[attr-defined]
        sys.modules["homeassistant.helpers.aiohttp_client"] = aio_mod

        cv_mod = types.ModuleType("homeassistant.helpers.config_validation")
        cv_mod.config_entry_only_config_schema = lambda domain: domain  # type: ignore[attr-defined]
        sys.modules["homeassistant.helpers.config_validation"] = cv_mod

        typing_mod = types.ModuleType("homeassistant.helpers.typing")
        typing_mod.ConfigType = dict  # type: ignore[attr-defined]
        sys.modules["homeassistant.helpers.typing"] = typing_mod

        # Load __init__.py with stubbed submodules
        pkg_name = "osmund_stub_pkg"
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(INTEGRATION_DIR)]
        sys.modules[pkg_name] = pkg

        mods = _load_pkg_modules("const", "api")
        api = mods["api"]

        # Stub coordinator & services so __init__.py executes cleanly
        coord_stub = types.ModuleType(f"{pkg_name}.coordinator")

        class _StubCoord:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                self.open_locations: list[Any] = []

            async def async_config_entry_first_refresh(self) -> None:
                return None

        coord_stub.OsmundAccountCoordinator = _StubCoord  # type: ignore[attr-defined]
        coord_stub.OsmundPriceCoordinator = _StubCoord  # type: ignore[attr-defined]
        coord_stub.RateLimitGate = lambda: object()  # type: ignore[attr-defined]
        coord_stub.key_expiry_issue_id = lambda eid: f"api_key_expiring_{eid}"  # type: ignore[attr-defined]
        sys.modules[f"{pkg_name}.coordinator"] = coord_stub

        svc_stub = types.ModuleType(f"{pkg_name}.services")
        svc_stub.async_register_services = lambda hass: None  # type: ignore[attr-defined]
        sys.modules[f"{pkg_name}.services"] = svc_stub

        init_spec = importlib.util.spec_from_file_location(
            f"{pkg_name}.__init__", INTEGRATION_DIR / "__init__.py"
        )
        assert init_spec is not None and init_spec.loader is not None
        init_mod = importlib.util.module_from_spec(init_spec)
        sys.modules[f"{pkg_name}.__init__"] = init_mod
        init_spec.loader.exec_module(init_mod)

        account_uuid = "94d922d1-fcc9-5571-b97c-e7e7d1aca4c7"

        class _FakeClient:
            def __init__(self, _key: str, _session: Any) -> None:
                pass

            async def async_get_key_details(self) -> Any:
                return api.KeyDetails(
                    name="HA",
                    prefix="osm_legacy12",
                    scopes=("prices:read",),
                    expires_at="2027-11-16T09:12:00+01:00",
                    account_id=account_uuid,
                )

        init_mod.OsmundApiClient = _FakeClient  # type: ignore[attr-defined]

        updated: list[tuple[str, str | None]] = []

        class _FakeConfigEntries:
            def __init__(self, entries: list[Any]) -> None:
                self._entries = entries

            def async_entries(self, _domain: str) -> list[Any]:
                return self._entries

            def async_update_entry(
                self, entry: Any, *, unique_id: str | None = None
            ) -> None:
                entry.unique_id = unique_id
                updated.append((entry.entry_id, unique_id))

            async def async_forward_entry_setups(
                self, _entry: Any, _platforms: Any
            ) -> None:
                return None

        entry = types.SimpleNamespace(
            entry_id="entry-1",
            unique_id="osm_legacy12",
            data={"api_key": "osm_dummy_key"},
            runtime_data=None,
            async_on_unload=lambda cb: None,
            add_update_listener=lambda cb: cb,
        )
        hass = types.SimpleNamespace(config_entries=_FakeConfigEntries([entry]))

        assert await init_mod.async_setup_entry(hass, entry) is True
        assert entry.unique_id == account_uuid
        assert updated == [("entry-1", account_uuid)]

        # If another entry already owns the account_id, skip migration safely
        updated.clear()
        entry_dup = types.SimpleNamespace(
            entry_id="entry-2",
            unique_id="osm_other123",
            data={"api_key": "osm_dummy_key"},
            runtime_data=None,
            async_on_unload=lambda cb: None,
            add_update_listener=lambda cb: cb,
        )
        hass_dup = types.SimpleNamespace(
            config_entries=_FakeConfigEntries([entry, entry_dup])
        )
        assert await init_mod.async_setup_entry(hass_dup, entry_dup) is True
        assert entry_dup.unique_id == "osm_other123"
        assert updated == []
    finally:
        _restore_modules(saved)


async def test_coordinator_deduplicates_warnings_and_logs_recovery(
    caplog: Any,
) -> None:
    """Log first endpoint error as WARNING, repeats as DEBUG, recovery as INFO."""
    import logging

    saved = _install_minimal_ha_stubs()
    try:
        mods = _load_pkg_modules("const", "api", "statistics", "coordinator")
        api = mods["api"]
        coord = mods["coordinator"]

        fixed_dk = datetime(2026, 11, 21, 10, 0, tzinfo=ZoneInfo("Europe/Copenhagen"))
        coord.danish_now = lambda: fixed_dk

        class _FlakyClient:
            def __init__(self) -> None:
                self.fail_standby = True

            async def async_list_locations(self) -> list[Any]:
                return [
                    api.Location.from_dict(
                        {
                            "id": "loc-1",
                            "label": "Hjem",
                            "priceArea": "DK1",
                            "state": "active",
                            "plan": "osmund_rolig",
                            "apiAccess": "open",
                            "plus": {
                                "status": "included",
                                "trialEndsOn": None,
                                "endsOn": None,
                            },
                            "consumptionThrough": None,
                            "meterResolution": "PT1H",
                            "ratedThrough": None,
                        }
                    )
                ]

            async def async_get_consumption(self, *args: Any, **kwargs: Any) -> Any:
                return api.Consumption.from_dict(
                    {
                        "locationId": "loc-1",
                        "resolution": "P1D",
                        "from": "2026-11-01",
                        "to": "2026-11-21",
                        "unit": "kWh",
                        "totalKwh": 0.0,
                        "values": [],
                    }
                )

            async def async_get_standby(self, *args: Any, **kwargs: Any) -> Any:
                if self.fail_standby:
                    raise api.OsmundApiError(
                        "Server error",
                        code="internal_error",
                        status=500,
                        request_id="req-99",
                    )
                return api.Standby.from_dict(
                    {"locationId": "loc-1", "unit": "kW", "months": []}
                )

        key_details = api.KeyDetails(
            name="HA",
            prefix="osm_abc",
            scopes=("consumption:read",),
            expires_at="2027-11-16T09:12:00+01:00",
        )
        client = _FlakyClient()
        acct = coord.OsmundAccountCoordinator(
            hass=None,
            config_entry=None,
            client=client,
            key_details=key_details,
            rate_limit_gate=coord.RateLimitGate(),
        )

        with caplog.at_level(logging.DEBUG):
            # 1st failure -> WARNING
            await acct._async_update_data()
            warnings_1 = [
                r
                for r in caplog.records
                if r.levelno == logging.WARNING and "standby" in r.getMessage()
            ]
            assert len(warnings_1) == 1
            assert "req-99" in warnings_1[0].getMessage()

            # 2nd consecutive failure -> DEBUG only (no new WARNING)
            caplog.clear()
            await acct._async_update_data()
            assert not [r for r in caplog.records if r.levelno == logging.WARNING]
            assert any(
                r.levelno == logging.DEBUG and "standby" in r.getMessage()
                for r in caplog.records
            )

            # Recovery -> INFO
            caplog.clear()
            client.fail_standby = False
            await acct._async_update_data()
            assert any(
                r.levelno == logging.INFO
                and "standby:loc-1 recovered" in r.getMessage()
                for r in caplog.records
            )
    finally:
        _restore_modules(saved)


def test_key_expiry_repair_issue_lifecycle() -> None:
    """Verify Repair warning is created within 30 days of expiry and cleared after."""
    saved = _install_minimal_ha_stubs()
    try:
        created: list[dict[str, Any]] = []
        deleted: list[tuple[str, str]] = []

        ir_mod = sys.modules["homeassistant.helpers.issue_registry"]
        ir_mod.async_create_issue = (  # type: ignore[attr-defined]
            lambda hass, domain, issue_id, **kwargs: created.append(
                {"domain": domain, "issue_id": issue_id, **kwargs}
            )
        )
        ir_mod.async_delete_issue = (  # type: ignore[attr-defined]
            lambda hass, domain, issue_id: deleted.append((domain, issue_id))
        )

        mods = _load_pkg_modules("const", "api", "statistics", "coordinator")
        api = mods["api"]
        coord = mods["coordinator"]

        entry = types.SimpleNamespace(entry_id="entry-1", title="Osmund Energi (HA)")
        now_utc = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)

        # Expiring in 20 days -> creates WARNING issue (within 30-day window)
        expiring_key = api.KeyDetails(
            name="HA Key",
            prefix="osm_exp123",
            scopes=("prices:read",),
            expires_at="2026-12-22T18:00:00+01:00",
        )
        coord.update_key_expiry_issue(object(), entry, expiring_key, now_utc)
        assert len(created) == 1
        assert created[0]["issue_id"] == "api_key_expiring_entry-1"
        assert created[0]["translation_key"] == "api_key_expiring"
        assert created[0]["translation_placeholders"]["days_remaining"] == "20"
        assert deleted == []

        # Rotated to key expiring in 90 days -> deletes issue
        fresh_key = api.KeyDetails(
            name="HA Key 2",
            prefix="osm_new456",
            scopes=("prices:read",),
            expires_at="2027-03-02T12:00:00+01:00",
        )
        coord.update_key_expiry_issue(object(), entry, fresh_key, now_utc)
        assert len(created) == 1
        assert deleted == [("osmund_energi", "api_key_expiring_entry-1")]
    finally:
        _restore_modules(saved)


def test_icons_json_valid_and_aligned_with_translations() -> None:
    """Validate icons.json keys, state mappings, and mdi: icon prefixes."""
    icons_path = INTEGRATION_DIR / "icons.json"
    assert icons_path.exists()
    icons = json.loads(icons_path.read_text(encoding="utf-8"))
    en = json.loads(
        (INTEGRATION_DIR / "translations" / "en.json").read_text(encoding="utf-8")
    )

    en_sensors = en["entity"]["sensor"]
    icon_sensors = icons["entity"]["sensor"]
    assert icon_sensors

    for key, spec in icon_sensors.items():
        assert key in en_sensors, f"Unknown sensor key in icons.json: {key}"
        assert spec["default"].startswith("mdi:")
        if "state" in spec:
            assert set(spec["state"]) == set(en_sensors[key]["state"])
            for state_icon in spec["state"].values():
                assert state_icon.startswith("mdi:")

    icon_services = icons["services"]
    assert set(icon_services) == set(en["services"])
    for svc_spec in icon_services.values():
        assert isinstance(svc_spec, dict)
        assert svc_spec["service"].startswith("mdi:")


def test_sensor_declares_parallel_updates_zero() -> None:
    """Ensure sensor.py sets PARALLEL_UPDATES = 0 (Silver quality scale)."""
    sensor_ast = ast.parse(
        (INTEGRATION_DIR / "sensor.py").read_text(encoding="utf-8")
    )
    found = False
    for node in sensor_ast.body:
        if (
            isinstance(node, ast.Assign)
            and any(
                isinstance(t, ast.Name) and t.id == "PARALLEL_UPDATES"
                for t in node.targets
            )
            and isinstance(node.value, ast.Constant)
            and node.value.value == 0
        ):
            found = True
    assert found, "sensor.py must define PARALLEL_UPDATES = 0"


async def test_async_remove_config_entry_device() -> None:
    """Allow removing stale/inactive location devices while protecting active ones."""
    saved = _install_minimal_ha_stubs()
    try:
        for mod_name in (
            "homeassistant.config_entries",
            "homeassistant.helpers.aiohttp_client",
            "homeassistant.helpers.config_validation",
            "homeassistant.helpers.typing",
        ):
            if mod_name not in saved:
                saved[mod_name] = sys.modules.get(mod_name)

        class _StubConfigEntry:
            def __class_getitem__(cls, _item: Any) -> type[Any]:
                return cls

        ce_mod = types.ModuleType("homeassistant.config_entries")
        ce_mod.ConfigEntry = _StubConfigEntry  # type: ignore[attr-defined]
        sys.modules["homeassistant.config_entries"] = ce_mod
        sys.modules["homeassistant.const"].Platform = types.SimpleNamespace(  # type: ignore[attr-defined]
            SENSOR="sensor"
        )
        aio_mod = types.ModuleType("homeassistant.helpers.aiohttp_client")
        aio_mod.async_get_clientsession = lambda hass: None  # type: ignore[attr-defined]
        sys.modules["homeassistant.helpers.aiohttp_client"] = aio_mod
        cv_mod = types.ModuleType("homeassistant.helpers.config_validation")
        cv_mod.config_entry_only_config_schema = lambda domain: domain  # type: ignore[attr-defined]
        sys.modules["homeassistant.helpers.config_validation"] = cv_mod
        typing_mod = types.ModuleType("homeassistant.helpers.typing")
        typing_mod.ConfigType = dict  # type: ignore[attr-defined]
        sys.modules["homeassistant.helpers.typing"] = typing_mod

        pkg_name = "osmund_stub_pkg"
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(INTEGRATION_DIR)]
        sys.modules[pkg_name] = pkg
        _load_pkg_modules("const", "api")

        coord_stub = types.ModuleType(f"{pkg_name}.coordinator")
        coord_stub.OsmundAccountCoordinator = object  # type: ignore[attr-defined]
        coord_stub.OsmundPriceCoordinator = object  # type: ignore[attr-defined]
        coord_stub.RateLimitGate = object  # type: ignore[attr-defined]
        coord_stub.key_expiry_issue_id = lambda eid: f"api_key_expiring_{eid}"  # type: ignore[attr-defined]
        sys.modules[f"{pkg_name}.coordinator"] = coord_stub

        svc_stub = types.ModuleType(f"{pkg_name}.services")
        svc_stub.async_register_services = lambda hass: None  # type: ignore[attr-defined]
        sys.modules[f"{pkg_name}.services"] = svc_stub

        init_spec = importlib.util.spec_from_file_location(
            f"{pkg_name}.__init__", INTEGRATION_DIR / "__init__.py"
        )
        assert init_spec is not None and init_spec.loader is not None
        init_mod = importlib.util.module_from_spec(init_spec)
        sys.modules[f"{pkg_name}.__init__"] = init_mod
        init_spec.loader.exec_module(init_mod)

        active_loc = types.SimpleNamespace(id="loc-active")
        acct_coord = types.SimpleNamespace(
            data=types.SimpleNamespace(locations={"loc-active": active_loc}),
            open_locations=[active_loc],
        )
        entry = types.SimpleNamespace(
            entry_id="entry-1",
            runtime_data=types.SimpleNamespace(account_coordinator=acct_coord),
        )

        # Account device cannot be removed manually
        acct_dev = types.SimpleNamespace(
            identifiers={("osmund_energi", "account_entry-1")}
        )
        assert (
            await init_mod.async_remove_config_entry_device(object(), entry, acct_dev)
            is False
        )

        # Active open location device cannot be removed manually
        active_dev = types.SimpleNamespace(
            identifiers={("osmund_energi", "loc-active")}
        )
        assert (
            await init_mod.async_remove_config_entry_device(object(), entry, active_dev)
            is False
        )

        # Closed/removed location device can be removed manually
        stale_dev = types.SimpleNamespace(
            identifiers={("osmund_energi", "loc-closed")}
        )
        assert (
            await init_mod.async_remove_config_entry_device(object(), entry, stale_dev)
            is True
        )
    finally:
        _restore_modules(saved)


def test_stale_location_device_pruning() -> None:
    """Prune location devices removed from account while preserving account & active."""
    saved = _install_minimal_ha_stubs()
    try:
        for mod_name in (
            "homeassistant.components.sensor",
            "homeassistant.helpers.entity_platform",
            "homeassistant.helpers.event",
        ):
            if mod_name not in saved:
                saved[mod_name] = sys.modules.get(mod_name)

        const_mod = sys.modules["homeassistant.const"]
        const_mod.EntityCategory = types.SimpleNamespace(DIAGNOSTIC="diagnostic")  # type: ignore[attr-defined]
        const_mod.UnitOfPower = types.SimpleNamespace(KILO_WATT="kW")  # type: ignore[attr-defined]

        sensor_base = types.ModuleType("homeassistant.components.sensor")
        sensor_base.SensorDeviceClass = types.SimpleNamespace(  # type: ignore[attr-defined]
            TIMESTAMP="timestamp",
            ENERGY="energy",
            POWER="power",
            MONETARY="monetary",
            DATE="date",
            ENUM="enum",
        )
        sensor_base.SensorStateClass = types.SimpleNamespace(MEASUREMENT="measurement")  # type: ignore[attr-defined]
        sensor_base.SensorEntity = object  # type: ignore[attr-defined]

        @dataclass(frozen=True, kw_only=True)
        class _SensorEntityDescription:
            key: str
            translation_key: str | None = None
            device_class: Any = None
            state_class: Any = None
            native_unit_of_measurement: Any = None
            suggested_display_precision: int | None = None
            entity_category: Any = None
            entity_registry_enabled_default: bool = True
            options: list[str] | None = None

        sensor_base.SensorEntityDescription = _SensorEntityDescription  # type: ignore[attr-defined]
        sys.modules["homeassistant.components.sensor"] = sensor_base

        ep_mod = types.ModuleType("homeassistant.helpers.entity_platform")
        ep_mod.AddConfigEntryEntitiesCallback = Any  # type: ignore[attr-defined]
        sys.modules["homeassistant.helpers.entity_platform"] = ep_mod

        ev_mod = types.ModuleType("homeassistant.helpers.event")
        ev_mod.async_track_time_change = lambda *args, **kwargs: (lambda: None)  # type: ignore[attr-defined]
        sys.modules["homeassistant.helpers.event"] = ev_mod

        uc_mod = sys.modules["homeassistant.helpers.update_coordinator"]

        class _CoordinatorEntity:
            def __class_getitem__(cls, _item: Any) -> type[Any]:
                return cls

            def __init__(self, coordinator: Any) -> None:
                self.coordinator = coordinator

        uc_mod.CoordinatorEntity = _CoordinatorEntity  # type: ignore[attr-defined]

        mods = _load_pkg_modules("const", "api", "statistics", "coordinator", "sensor")
        sensor_mod = mods["sensor"]

        class _DeviceReg:
            def __init__(self, devices: list[Any]) -> None:
                self.devices = {d.id: d for d in devices}
                self.removed: list[str] = []

            def async_remove_device(self, device_id: str) -> None:
                self.removed.append(device_id)
                self.devices.pop(device_id, None)

        reg = _DeviceReg(
            [
                types.SimpleNamespace(
                    id="dev-acct",
                    identifiers={("osmund_energi", "account_entry-1")},
                ),
                types.SimpleNamespace(
                    id="dev-active",
                    identifiers={("osmund_energi", "loc-1")},
                ),
                types.SimpleNamespace(
                    id="dev-stale",
                    identifiers={("osmund_energi", "loc-gone")},
                ),
            ]
        )
        hass = types.SimpleNamespace(_device_registry=reg)
        entry = types.SimpleNamespace(entry_id="entry-1")

        # Failed update must NOT prune anything
        failed_coord = types.SimpleNamespace(
            last_update_success=False,
            data=types.SimpleNamespace(locations={"loc-1": object()}),
        )
        sensor_mod._async_prune_stale_location_devices(hass, entry, failed_coord)
        assert reg.removed == []

        # Successful update prunes only loc-gone, keeping account and loc-1
        ok_coord = types.SimpleNamespace(
            last_update_success=True,
            data=types.SimpleNamespace(locations={"loc-1": object()}),
        )
        sensor_mod._async_prune_stale_location_devices(hass, entry, ok_coord)
        assert reg.removed == ["dev-stale"]
        assert set(reg.devices) == {"dev-acct", "dev-active"}
    finally:
        _restore_modules(saved)
