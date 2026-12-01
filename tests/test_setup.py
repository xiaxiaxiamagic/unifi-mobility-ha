"""Tests for capability-based setup and entity ID migration."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from custom_components.unifi_mobility import async_migrate_entry
from custom_components.unifi_mobility.binary_sensor import (
    async_setup_entry as setup_binary,
)
from custom_components.unifi_mobility.sensor import async_setup_entry as setup_sensors


class FakeCoordinator:
    def __init__(self, data, sections) -> None:
        self.data = data
        self.sections = sections
        self.last_update_success = True

    def section_available(self, section: str) -> bool:
        return section in self.sections

    def async_add_listener(self, *_args, **_kwargs):
        return lambda: None


@pytest.mark.asyncio
async def test_sensor_setup_uses_detected_capabilities() -> None:
    coordinator = FakeCoordinator({"low": {"fw": "1.2.3"}}, {"low"})
    entry = SimpleNamespace(
        runtime_data=coordinator,
        unique_id="device",
        title="UMR",
        data={"host": "192.0.2.1"},
    )
    added = []
    await setup_sensors(None, entry, lambda entities: added.extend(entities))
    assert [entity.entity_description.key for entity in added] == [
        "firmware",
        "serving_technology",
    ]


@pytest.mark.asyncio
async def test_serving_technology_waits_for_a_later_poll() -> None:
    """An empty first poll must not omit the sensor permanently."""
    coordinator = FakeCoordinator({"low": {"fw": "1.2.3"}}, {"low"})
    entry = SimpleNamespace(
        runtime_data=coordinator,
        unique_id="device",
        title="UMR",
        data={"host": "192.0.2.1"},
    )
    added = []
    await setup_sensors(None, entry, lambda entities: added.extend(entities))
    sensor = next(
        entity
        for entity in added
        if entity.entity_description.key == "serving_technology"
    )
    assert sensor.native_value is None
    assert sensor.available is False
    coordinator.data = {
        "low": {"fw": "1.2.3", "lte_mode": "umts"},
        "high": {"lte_mode": "umts", "rx_channel": 250, "tx_channel": 18250},
        "status": {"lte": {"band": "eutran-1"}},
    }
    coordinator.sections = {"low", "high", "status"}
    assert sensor.native_value == "lte"
    assert sensor.available is True


@pytest.mark.asyncio
async def test_false_binary_value_is_still_created() -> None:
    coordinator = FakeCoordinator({"status": {"online": False}}, {"status"})
    entry = SimpleNamespace(
        runtime_data=coordinator,
        unique_id="device",
        title="UMR",
        data={"host": "192.0.2.1"},
    )
    added = []
    await setup_binary(None, entry, lambda entities: added.extend(entities))
    assert [entity.entity_description.key for entity in added] == ["connectivity"]


@pytest.mark.asyncio
async def test_migration_renames_only_generated_ids() -> None:
    registry = MagicMock()
    registry.async_get.return_value = None
    hass = SimpleNamespace(config_entries=MagicMock())
    entry = SimpleNamespace(
        entry_id="entry", version=1, unique_id="device", title="UMR Industrial EU"
    )
    registry_entries = [
        SimpleNamespace(
            platform="unifi_mobility",
            unique_id="device_firmware",
            entity_id="sensor.umr_industrial_eu",
        ),
        SimpleNamespace(
            platform="unifi_mobility",
            unique_id="device_operator",
            entity_id="sensor.my_custom_operator",
        ),
        SimpleNamespace(
            platform="unifi_mobility",
            unique_id="device_data_limit",
            entity_id="sensor.umr_industrial_eu_data_size_2",
        ),
    ]
    with (
        patch("custom_components.unifi_mobility.er.async_get", return_value=registry),
        patch(
            "custom_components.unifi_mobility.er.async_entries_for_config_entry",
            return_value=registry_entries,
        ),
    ):
        assert await async_migrate_entry(hass, entry)
    assert registry.async_update_entity.call_count == 2
    registry.async_update_entity.assert_any_call(
        "sensor.umr_industrial_eu",
        new_entity_id="sensor.umr_industrial_eu_firmware",
    )
    registry.async_update_entity.assert_any_call(
        "sensor.umr_industrial_eu_data_size_2",
        new_entity_id="sensor.umr_industrial_eu_data_limit",
    )
    hass.config_entries.async_update_entry.assert_called_once_with(entry, version=4)
