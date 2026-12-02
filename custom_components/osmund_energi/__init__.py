"""The Osmund Energi integration."""

import logging
from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import (
    KeyDetails,
    OsmundApiClient,
    OsmundApiError,
    OsmundAuthError,
)
from .const import DOMAIN
from .coordinator import (
    OsmundAccountCoordinator,
    OsmundPriceCoordinator,
    RateLimitGate,
    key_expiry_issue_id,
)
from .services import async_register_services

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS: list[Platform] = [Platform.SENSOR]


@dataclass(slots=True)
class OsmundRuntimeData:
    """Runtime data stored on a config entry."""

    client: OsmundApiClient
    key_details: KeyDetails
    rate_limit_gate: RateLimitGate
    account_coordinator: OsmundAccountCoordinator
    price_coordinator: OsmundPriceCoordinator


type OsmundConfigEntry = ConfigEntry[OsmundRuntimeData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the Osmund Energi domain services."""
    async_register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: OsmundConfigEntry) -> bool:
    """Set up Osmund Energi from a config entry."""
    async_register_services(hass)

    session = async_get_clientsession(hass)
    client = OsmundApiClient(entry.data[CONF_API_KEY], session)

    try:
        key_details = await client.async_get_key_details()
    except OsmundAuthError as err:
        _LOGGER.warning(
            "Osmund Energi authentication failed for entry %s: %s",
            entry.entry_id,
            err,
        )
        raise ConfigEntryAuthFailed(
            "Osmund Energi API key is invalid, expired, or revoked"
        ) from err
    except OsmundApiError as err:
        _LOGGER.debug(
            "Osmund Energi setup deferred for entry %s: %s",
            entry.entry_id,
            err,
        )
        raise ConfigEntryNotReady(
            f"Unable to connect to Osmund Energi API: {err}"
        ) from err

    _LOGGER.debug(
        "Setting up Osmund Energi entry %s (prefix=%s, account_id=%s, scopes=%s)",
        entry.entry_id,
        key_details.prefix,
        key_details.account_id,
        list(key_details.scopes),
    )

    if (
        key_details.account_id is not None
        and entry.unique_id != key_details.account_id
    ):
        existing_unique_ids = {
            other.unique_id
            for other in hass.config_entries.async_entries(DOMAIN)
            if other.entry_id != entry.entry_id
        }
        if key_details.account_id not in existing_unique_ids:
            _LOGGER.debug(
                "Migrating config entry %s unique_id to Osmund account ID",
                entry.entry_id,
            )
            hass.config_entries.async_update_entry(
                entry, unique_id=key_details.account_id
            )

    rate_limit_gate = RateLimitGate()
    account_coordinator = OsmundAccountCoordinator(
        hass,
        entry,
        client,
        key_details,
        rate_limit_gate,
    )
    await account_coordinator.async_config_entry_first_refresh()

    price_coordinator = OsmundPriceCoordinator(
        hass,
        entry,
        client,
        account_coordinator,
        rate_limit_gate,
    )
    await price_coordinator.async_config_entry_first_refresh()

    entry.runtime_data = OsmundRuntimeData(
        client=client,
        key_details=key_details,
        rate_limit_gate=rate_limit_gate,
        account_coordinator=account_coordinator,
        price_coordinator=price_coordinator,
    )

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    _LOGGER.debug(
        "Osmund Energi entry %s ready (%d open location(s))",
        entry.entry_id,
        len(account_coordinator.open_locations),
    )

    return True


async def _async_update_listener(
    hass: HomeAssistant, entry: OsmundConfigEntry
) -> None:
    """Reload the integration when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: OsmundConfigEntry) -> bool:
    """Unload an Osmund Energi config entry."""
    return bool(await hass.config_entries.async_unload_platforms(entry, PLATFORMS))


async def async_remove_entry(hass: HomeAssistant, entry: OsmundConfigEntry) -> None:
    """Clean up repair issues when a config entry is removed."""
    ir.async_delete_issue(hass, DOMAIN, key_expiry_issue_id(entry.entry_id))


async def async_remove_config_entry_device(
    hass: HomeAssistant,
    config_entry: OsmundConfigEntry,
    device_entry: dr.DeviceEntry,
) -> bool:
    """Allow manual removal of location devices that are no longer active."""
    account_identifier = (DOMAIN, f"account_{config_entry.entry_id}")
    if account_identifier in device_entry.identifiers:
        return False

    runtime = getattr(config_entry, "runtime_data", None)
    if runtime is None or runtime.account_coordinator.data is None:
        return True

    active_location_ids = {
        loc.id for loc in runtime.account_coordinator.open_locations
    }
    return not any(
        domain == DOMAIN and identifier in active_location_ids
        for domain, identifier in device_entry.identifiers
    )
