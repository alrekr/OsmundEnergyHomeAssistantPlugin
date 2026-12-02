"""Service actions for the Osmund Energi integration."""

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .api import OsmundApiError
from .const import (
    ATTR_CONFIG_ENTRY_ID,
    ATTR_DAY,
    ATTR_LOCATION_ID,
    ATTR_RESOLUTION,
    DAY_BOTH,
    DAY_TODAY,
    DAY_TOMORROW,
    DOMAIN,
    OPTION_RESOLUTION_HOURLY,
    OPTION_RESOLUTION_QUARTER_HOURLY,
    OPTION_TO_API_RESOLUTION,
    PRICE_RESOLUTION_HOURLY,
    PRICE_RESOLUTION_QUARTER_HOURLY,
    SCOPE_PRICES_READ,
    SERVICE_GET_PRICES,
)

_LOGGER = logging.getLogger(__name__)

SERVICE_GET_PRICES_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Optional(ATTR_LOCATION_ID): cv.string,
        vol.Optional(ATTR_DAY, default=DAY_TODAY): vol.In(
            [DAY_TODAY, DAY_TOMORROW, DAY_BOTH]
        ),
        vol.Optional(ATTR_RESOLUTION): vol.In(
            [
                OPTION_RESOLUTION_HOURLY,
                OPTION_RESOLUTION_QUARTER_HOURLY,
                PRICE_RESOLUTION_HOURLY,
                PRICE_RESOLUTION_QUARTER_HOURLY,
            ]
        ),
    }
)


def _resolve_config_entry(hass: HomeAssistant, entry_id: str | None) -> Any:
    """Resolve the target Osmund Energi config entry."""
    loaded_entries = [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    ]
    if not loaded_entries:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="no_loaded_entries",
        )

    if entry_id is not None:
        for entry in loaded_entries:
            if entry.entry_id == entry_id:
                return entry
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="entry_not_loaded",
            translation_placeholders={"entry_id": entry_id},
        )

    if len(loaded_entries) > 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="multiple_entries",
        )
    return loaded_entries[0]


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register Osmund Energi domain services (idempotent)."""
    if hass.services.has_service(DOMAIN, SERVICE_GET_PRICES):
        return

    async def _async_handle_get_prices(call: ServiceCall) -> ServiceResponse:
        entry = _resolve_config_entry(hass, call.data.get(ATTR_CONFIG_ENTRY_ID))
        runtime = entry.runtime_data
        account_coordinator = runtime.account_coordinator
        price_coordinator = runtime.price_coordinator

        if not account_coordinator.key_details.has_scope(SCOPE_PRICES_READ):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="missing_prices_scope",
            )

        open_locations = account_coordinator.open_locations
        if not open_locations:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="no_open_locations",
            )

        location_id: str | None = call.data.get(ATTR_LOCATION_ID)
        if location_id is not None:
            location = next(
                (loc for loc in open_locations if loc.id == location_id), None
            )
            if location is None:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="location_not_found",
                    translation_placeholders={"location_id": location_id},
                )
        elif len(open_locations) == 1:
            location = open_locations[0]
        else:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="multiple_locations",
            )

        day: str = call.data[ATTR_DAY]
        raw_resolution: str | None = call.data.get(ATTR_RESOLUTION)
        requested_resolution: str | None = (
            OPTION_TO_API_RESOLUTION[raw_resolution]
            if raw_resolution is not None
            else None
        )

        _LOGGER.debug(
            "Handling %s.%s (location_id=%s, day=%s, requested_resolution=%s)",
            DOMAIN,
            SERVICE_GET_PRICES,
            location.id,
            day,
            requested_resolution,
        )

        try:
            resolution, days = await price_coordinator.async_get_prices_for_service(
                location,
                day,
                requested_resolution,
            )
        except OsmundApiError as err:
            _LOGGER.warning(
                "Service %s.%s failed for location %s: %s",
                DOMAIN,
                SERVICE_GET_PRICES,
                location.id,
                err,
            )
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="fetch_prices_failed",
                translation_placeholders={"error": str(err)},
            ) from err

        _LOGGER.debug(
            "Service %s.%s returning resolution=%s dates=%s for location %s",
            DOMAIN,
            SERVICE_GET_PRICES,
            resolution,
            sorted(days),
            location.id,
        )

        return {
            "location_id": location.id,
            "price_area": location.price_area,
            "currency": "DKK",
            "unit": "kr/kWh",
            "resolution": resolution,
            "days": {
                date_str: price_day.to_service_dict()
                for date_str, price_day in days.items()
            },
        }

    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_PRICES,
        _async_handle_get_prices,
        schema=SERVICE_GET_PRICES_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
