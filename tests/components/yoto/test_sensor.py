"""Tests for the Yoto sensor platform."""

from unittest.mock import MagicMock, patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from syrupy.assertion import SnapshotAssertion
from yoto_api import YotoAPIError

from homeassistant.components.yoto.const import SCAN_INTERVAL
from homeassistant.const import STATE_UNAVAILABLE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from . import setup_integration
from .conftest import PLAYER_ID

from tests.common import MockConfigEntry, async_fire_time_changed, snapshot_platform

pytestmark = pytest.mark.usefixtures("setup_credentials")

ENTITY_ID = "sensor.nursery_yoto_battery"
CARD_SENSOR = "sensor.nursery_yoto_card_slot"


@pytest.mark.usefixtures("mock_yoto_client")
async def test_all_entities(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Snapshot every Yoto sensor entity."""
    with patch("homeassistant.components.yoto.PLATFORMS", [Platform.SENSOR]):
        await setup_integration(hass, mock_config_entry)

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


async def test_battery_retains_last_value_when_player_goes_offline(
    hass: HomeAssistant,
    mock_yoto_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Keep the battery reading, but not live state, while the player is off."""
    player = mock_yoto_client.players[PLAYER_ID]
    player.status.battery_level_percentage = 0

    with patch("homeassistant.components.yoto.PLATFORMS", [Platform.SENSOR]):
        await setup_integration(hass, mock_config_entry)

    on_update = mock_yoto_client.connect_events.call_args.args[1]
    player.is_online = False
    on_update(player)
    await hass.async_block_till_done()

    battery = hass.states.get(ENTITY_ID)
    card = hass.states.get(CARD_SENSOR)
    assert battery is not None and battery.state == "0"
    assert card is not None and card.state == STATE_UNAVAILABLE

    player.is_online = True
    player.status.battery_level_percentage = 25
    on_update(player)
    await hass.async_block_till_done()

    battery = hass.states.get(ENTITY_ID)
    card = hass.states.get(CARD_SENSOR)
    assert battery is not None and battery.state == "25"
    assert card is not None and card.state == "physical"


async def test_offline_battery_unavailable_without_reading(
    hass: HomeAssistant,
    mock_yoto_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Keep the offline battery sensor unavailable until it has a reading."""
    player = mock_yoto_client.players[PLAYER_ID]
    player.is_online = False
    player.status.battery_level_percentage = None

    with patch("homeassistant.components.yoto.PLATFORMS", [Platform.SENSOR]):
        await setup_integration(hass, mock_config_entry)

    battery = hass.states.get(ENTITY_ID)
    assert battery is not None and battery.state == STATE_UNAVAILABLE


async def test_offline_battery_unavailable_when_cloud_refresh_fails(
    hass: HomeAssistant,
    mock_yoto_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A stored battery reading does not hide a cloud outage."""
    mock_yoto_client.players[PLAYER_ID].is_online = False

    with patch("homeassistant.components.yoto.PLATFORMS", [Platform.SENSOR]):
        await setup_integration(hass, mock_config_entry)

    battery = hass.states.get(ENTITY_ID)
    assert battery is not None and battery.state == "75"

    mock_yoto_client.refresh.side_effect = YotoAPIError("boom")
    freezer.tick(SCAN_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    battery = hass.states.get(ENTITY_ID)
    assert battery is not None and battery.state == STATE_UNAVAILABLE
