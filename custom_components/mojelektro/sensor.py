from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)

from homeassistant.const import (
    UnitOfEnergy,
    UnitOfPower,
)


from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntryType
import os
import json

from .const import DOMAIN, CONF_TOKEN, CONF_METER_ID, CONF_DECIMAL
from .moj_elektro_api import MojElektroApi  # Ensure this matches the actual location and name
import logging
from datetime import timedelta

_LOGGER = logging.getLogger(__name__)

# Read once at import (executor thread), never inside the event loop.
with open(os.path.join(os.path.dirname(__file__), "manifest.json"), encoding="utf-8") as _f:
    VERSION = json.load(_f).get("version", "Unknown")


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities):
    """Set up MojeElektro sensors dynamically from a config entry."""


    token = entry.data[CONF_TOKEN]
    meter_id = entry.data[CONF_METER_ID]
    decimal = entry.data.get(CONF_DECIMAL)
    session = async_get_clientsession(hass)


    api = MojElektroApi(token, meter_id, decimal, session)

    # Initialize the update coordinator
    coordinator = DataUpdateCoordinator(
        hass,
        _LOGGER,
        name="mojelektro_sensor",
        update_method=api.getData,
        update_interval=timedelta(seconds=30),  # Adjust as necessary
    )

    # Fetch initial data
    await coordinator.async_refresh()

    # Store coordinator for reference in sensor entities
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    # Corrected part: Directly iterate over keys of coordinator.data
    sensors = [
        MojElektroSensor(coordinator, entry.entry_id, measurement, meter_id, hass)
        for measurement in coordinator.data.keys()
    ]
    async_add_entities(sensors)


class MojElektroSensor(CoordinatorEntity, SensorEntity):
    """Representation of a Sensor from MojElektro."""

    def __init__(self, coordinator, entry_id, measurement_name, meter_id, hass):


        super().__init__(coordinator)

        # Store meter_id as an instance variable
        self.meter_id = meter_id

        # Must stay byte-identical to the ids v0.2.6 registered, or every entity
        # (and its statistics) is orphaned. v0.2.6 derived it via
        # generate_entity_id(), which only matched this by luck of no collision.
        self._attr_unique_id = f"{meter_id}-sensor.{DOMAIN}_{measurement_name.lower()}"
        self._attr_name = f"Moj Elektro {measurement_name.replace('_', ' ')}"
        self.measurement_name = measurement_name
        self._last_known_state = None

        if self.measurement_name.startswith('casovni_blok'):
            # For casovni_blok sensors
            self._attr_native_unit_of_measurement = UnitOfPower.KILO_WATT
            self._attr_device_class = SensorDeviceClass.POWER  # Use POWER device class for power sensors
            self._attr_icon = "mdi:flash"
        else:
            # For other sensors
            self._attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
            self._attr_device_class = SensorDeviceClass.ENERGY
            self._attr_state_class = SensorStateClass.TOTAL_INCREASING
            self._attr_icon = "mdi:transmission-tower"

            
    @property
    def device_info(self):
        """Return device information for grouping sensors under a device."""
        return {
            "identifiers": {(DOMAIN, self.meter_id)},  # Use the stored meter_id
            "name": "Moj Elektro",
            "manufacturer": "Moj Elektro",
            "model": str(self.meter_id),  # was {self.meter_id}: a set, rejected since HA 2026.12
            "sw_version": VERSION,
            "entry_type": DeviceEntryType.SERVICE,  # Use enum instead of string
        }

    @property
    def native_value(self):
        """Return the state of the sensor."""
        data = self.coordinator.data.get(self.measurement_name)
        if data is not None:
            try:
                # Store the current data as the last known good state
                self._last_known_state = float(data)
                return self._last_known_state
            except ValueError:
                pass
        
        # If data is None or invalid, return the last known good state for casovni_blok sensors
        if self.measurement_name.startswith('casovni_blok'):
            return self._last_known_state
            
        return None
