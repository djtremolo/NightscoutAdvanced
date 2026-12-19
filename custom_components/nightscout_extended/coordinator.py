"""Data update coordinators for the Nightscout integration."""

from dataclasses import dataclass
from datetime import timedelta
import hashlib
import logging
from typing import Any, override

from aiohttp import ClientError, ClientResponseError, ClientSession
from py_nightscout import Api as NightscoutAPI
from py_nightscout.models import SGV, ServerStatus

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(minutes=1)
STATUS_SCAN_INTERVAL = timedelta(hours=1)


@dataclass
class NightscoutData:
    """Runtime data for a Nightscout config entry."""

    glucose: NightscoutGlucoseCoordinator
    status: NightscoutStatusCoordinator
    device_status: NightscoutDeviceStatusCoordinator
    profile: NightscoutProfileCoordinator
    properties: NightscoutPropertiesCoordinator


type NightscoutConfigEntry = ConfigEntry[NightscoutData]


class NightscoutGlucoseCoordinator(DataUpdateCoordinator[SGV | None]):
    """Fetch the latest glucose reading from Nightscout."""

    config_entry: NightscoutConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: NightscoutConfigEntry,
        api: NightscoutAPI,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.api = api

    @override
    async def _async_update_data(self) -> SGV | None:
        """Fetch the latest glucose reading, or None if there is none."""
        try:
            values = await self.api.get_sgvs()
        except (ClientError, TimeoutError, OSError) as error:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_error",
                translation_placeholders={"error": str(error)},
            ) from error
        return values[0] if values else None


class NightscoutDeviceStatusCoordinator(DataUpdateCoordinator[dict[str, Any] | None]):
    """Fetch the latest Nightscout device status."""

    config_entry: NightscoutConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: NightscoutConfigEntry,
        session: ClientSession,
        server_url: str,
        api_key: str | None,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN} device status",
            update_interval=SCAN_INTERVAL,
        )
        self.session = session
        self.server_url = server_url.rstrip("/")
        self.api_key = api_key

    @override
    async def _async_update_data(self) -> dict[str, Any] | None:
        """Fetch the latest device status record, if available."""
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["api-secret"] = hashlib.sha1(self.api_key.encode()).hexdigest()
        try:
            async with self.session.get(
                f"{self.server_url}/api/v1/devicestatus.json?count=1",
                headers=headers,
            ) as response:
                response.raise_for_status()
                values = await response.json()
        except ClientResponseError as error:
            if error.status in (401, 403, 404):
                return None
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_error",
                translation_placeholders={"error": str(error)},
            ) from error
        except (ClientError, TimeoutError, OSError) as error:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_error",
                translation_placeholders={"error": str(error)},
            ) from error
        if not isinstance(values, list) or not values:
            return None
        return values[0] if isinstance(values[0], dict) else None


class NightscoutPropertiesCoordinator(DataUpdateCoordinator[dict[str, Any] | None]):
    """Fetch calculated Nightscout properties."""

    config_entry: NightscoutConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: NightscoutConfigEntry,
        session: ClientSession,
        server_url: str,
        api_key: str | None,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN} properties",
            update_interval=SCAN_INTERVAL,
        )
        self.session = session
        self.server_url = server_url.rstrip("/")
        self.api_key = api_key

    @override
    async def _async_update_data(self) -> dict[str, Any] | None:
        """Fetch calculated Nightscout properties."""
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["api-secret"] = hashlib.sha1(self.api_key.encode()).hexdigest()
        try:
            async with self.session.get(
                f"{self.server_url}/api/v2/properties", headers=headers
            ) as response:
                response.raise_for_status()
                values = await response.json()
        except ClientResponseError as error:
            if error.status in (401, 403, 404):
                return None
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_error",
                translation_placeholders={"error": str(error)},
            ) from error
        except (ClientError, TimeoutError, OSError) as error:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_error",
                translation_placeholders={"error": str(error)},
            ) from error
        return values if isinstance(values, dict) else None


class NightscoutProfileCoordinator(DataUpdateCoordinator[list[dict[str, Any]] | None]):
    """Fetch Nightscout profile definitions."""

    config_entry: NightscoutConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: NightscoutConfigEntry,
        session: ClientSession,
        server_url: str,
        api_key: str | None,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN} profiles",
            update_interval=STATUS_SCAN_INTERVAL,
        )
        self.session = session
        self.server_url = server_url.rstrip("/")
        self.api_key = api_key

    @override
    async def _async_update_data(self) -> list[dict[str, Any]] | None:
        """Fetch profile definitions."""
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["api-secret"] = hashlib.sha1(self.api_key.encode()).hexdigest()
        try:
            async with self.session.get(
                f"{self.server_url}/api/v1/profile.json", headers=headers
            ) as response:
                response.raise_for_status()
                values = await response.json()
        except ClientResponseError as error:
            if error.status in (401, 403, 404):
                return None
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_error",
                translation_placeholders={"error": str(error)},
            ) from error
        except (ClientError, TimeoutError, OSError) as error:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_error",
                translation_placeholders={"error": str(error)},
            ) from error
        return values if isinstance(values, list) else []


class NightscoutStatusCoordinator(DataUpdateCoordinator[ServerStatus]):
    """Fetch the server status, including the configured thresholds."""

    config_entry: NightscoutConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: NightscoutConfigEntry,
        api: NightscoutAPI,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN} status",
            update_interval=STATUS_SCAN_INTERVAL,
        )
        self.api = api

    @override
    async def _async_update_data(self) -> ServerStatus:
        """Fetch the server status."""
        try:
            return await self.api.get_server_status()
        except (ClientError, TimeoutError, OSError) as error:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_error",
                translation_placeholders={"error": str(error)},
            ) from error
