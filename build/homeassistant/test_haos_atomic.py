"""Exercise the HA OS subscriber against the actual 2026.12 Core runtime."""

from datetime import datetime, timedelta, timezone
import asyncio
import hashlib
import importlib
import os
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
from types import MappingProxyType
import unittest
from unittest.mock import AsyncMock, Mock, patch

from homeassistant import const as ha_const
from homeassistant.config_entries import (
    ConfigEntryChange,
    ConfigEntryState,
    SIGNAL_CONFIG_ENTRY_CHANGED,
)
from homeassistant.core import CoreState
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from dsmr_parser.clients.protocol import DSMRProtocol
from dsmr_parser.exceptions import InvalidChecksumError

from custom_components.dsmr_atomic import async_setup_entry
from custom_components.dsmr_atomic.const import REVIEWED_DSMR_SENSOR_CONTRACTS
from custom_components.dsmr_atomic.sensor import AtomicGridSensor


def telegram(stamp, imported=0.5, exported=0.1):
    return SimpleNamespace(
        P1_MESSAGE_TIMESTAMP=SimpleNamespace(value=stamp),
        CURRENT_ELECTRICITY_USAGE=SimpleNamespace(value=imported, unit="kW"),
        CURRENT_ELECTRICITY_DELIVERY=SimpleNamespace(value=exported, unit="kW"),
    )


class SubscriberTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.source = SimpleNamespace(entry_id="meter", state=ConfigEntryState.LOADED)
        self.sensor = AtomicGridSensor(self.source)
        self.hass = Mock()
        self.hass.data = {}
        self.sensor.hass = self.hass
        self.sensor.async_write_ha_state = Mock()
        self.timer = patch(
            "custom_components.dsmr_atomic.sensor.async_call_later", return_value=Mock()
        )
        self.timer.start()
        self.addCleanup(self.timer.stop)
        await self.sensor.async_added_to_hass()

    def send(self, value):
        async_dispatcher_send(self.hass, "dsmr_telegram_meter", value)

    async def test_same_telegram_replay_disconnect_and_recovery(self):
        now = datetime.now(timezone.utc)
        self.send(telegram(now))
        self.assertEqual(self.sensor.native_value, 1)
        self.assertEqual(self.sensor.extra_state_attributes["import_w"], 500)
        self.assertEqual(self.sensor.extra_state_attributes["export_w"], 100)
        self.send(telegram(now, 0.2, 0.3))
        self.assertFalse(self.sensor.available)
        self.assertEqual(self.sensor.extra_state_attributes["reason"], "nonadvancing_meter_timestamp")
        self.send(telegram(now + timedelta(seconds=1)))
        self.assertEqual(self.sensor.native_value, 2)
        self.send(None)
        self.assertFalse(self.sensor.available)
        self.send(telegram(now + timedelta(seconds=2)))
        self.assertEqual(self.sensor.native_value, 3)
        self.sensor._expire(None)
        self.assertFalse(self.sensor.available)
        self.assertNotIn("import_w", self.sensor.extra_state_attributes)

    async def test_reload_and_missing_fields_fail_closed(self):
        now = datetime.now(timezone.utc)
        self.send(telegram(now))
        self.source.state = ConfigEntryState.UNLOAD_IN_PROGRESS
        async_dispatcher_send(
            self.hass, SIGNAL_CONFIG_ENTRY_CHANGED, ConfigEntryChange.UPDATED, self.source
        )
        self.assertFalse(self.sensor.available)
        self.send(telegram(now + timedelta(seconds=1)))
        self.assertFalse(self.sensor.available)
        self.source.state = ConfigEntryState.LOADED
        self.send(SimpleNamespace())
        self.assertEqual(self.sensor.extra_state_attributes["reason"], "missing_required_fields")
        self.send(telegram(now))
        self.assertEqual(self.sensor.extra_state_attributes["reason"], "nonadvancing_meter_timestamp")
        self.send(telegram(now + timedelta(seconds=2)))
        self.assertEqual(self.sensor.native_value, 2)


class CompatibilityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.hass = Mock()
        self.hass.async_add_executor_job = AsyncMock(side_effect=lambda fn: fn())
        self.hass.config_entries.async_forward_entry_setups = AsyncMock()
        self.source = SimpleNamespace(entry_id="meter", domain="dsmr")
        self.hass.config_entries.async_get_entry.return_value = self.source
        self.entry = SimpleNamespace(
            entry_id="subscriber", data={"dsmr_entry_id": "meter"}
        )
        self.registry = Mock()
        self.registry.async_get_entity_id.side_effect = lambda domain, platform, unique: (
            "sensor.dsmr_atomic_grid_sample" if platform == "dsmr" else None
        )
        self.registry.async_get.return_value = SimpleNamespace(config_entry_id="meter")
        core_sensor = importlib.import_module("homeassistant.components.dsmr.sensor")
        self.integration = SimpleNamespace(
            is_built_in=True, async_get_platform=AsyncMock(return_value=core_sensor)
        )
        self.get_integration = patch(
            "custom_components.dsmr_atomic.async_get_integration",
            AsyncMock(return_value=self.integration),
        )
        self.get_registry = patch(
            "custom_components.dsmr_atomic.er.async_get", return_value=self.registry
        )
        self.get_integration.start()
        self.mock_get_registry = self.get_registry.start()
        self.addCleanup(self.get_integration.stop)
        self.addCleanup(self.get_registry.stop)

    async def test_2026_12_0_reviewed_source_and_registry_migration(self):
        core_sensor = await self.integration.async_get_platform("sensor")
        checksum = hashlib.sha256(Path(core_sensor.__file__).read_bytes()).hexdigest()
        self.assertIn(checksum, REVIEWED_DSMR_SENSOR_CONTRACTS)
        with patch("custom_components.dsmr_atomic.ha_const.__version__", "2026.12.0"):
            await async_setup_entry(self.hass, self.entry)
        self.registry.async_update_entity_platform.assert_called_once_with(
            "sensor.dsmr_atomic_grid_sample",
            "dsmr_atomic",
            new_config_entry_id="subscriber",
        )
        self.hass.config_entries.async_forward_entry_setups.assert_awaited_once()

    async def test_2026_12_1_uses_same_approved_contract(self):
        with patch("custom_components.dsmr_atomic.ha_const.__version__", "2026.12.1"):
            await async_setup_entry(self.hass, self.entry)
        self.registry.async_update_entity_platform.assert_called_once()
        self.hass.config_entries.async_forward_entry_setups.assert_awaited_once()

    async def test_new_core_version_with_approved_contract_is_not_version_gated(self):
        with patch("custom_components.dsmr_atomic.ha_const.__version__", "2099.1.0"):
            await async_setup_entry(self.hass, self.entry)
        self.registry.async_update_entity_platform.assert_called_once()
        self.hass.config_entries.async_forward_entry_setups.assert_awaited_once()

    async def test_patch_release_with_approved_contract_succeeds(self):
        with patch("custom_components.dsmr_atomic.ha_const.__version__", "2026.12.2"):
            await async_setup_entry(self.hass, self.entry)
        self.registry.async_update_entity_platform.assert_called_once()
        self.hass.config_entries.async_forward_entry_setups.assert_awaited_once()

    async def test_unreviewed_source_fails_before_setup_side_effects(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sensor.py"
            path.write_text("# different", encoding="utf-8")
            checksum = hashlib.sha256(path.read_bytes()).hexdigest()
            self.integration.async_get_platform.return_value = SimpleNamespace(
                __file__=str(path)
            )
            with (
                patch(
                    "custom_components.dsmr_atomic.ha_const.__version__", "2027.1.0"
                ),
                self.assertRaises(ConfigEntryError) as error,
            ):
                await async_setup_entry(self.hass, self.entry)
        self.assertIn("2027.1.0", str(error.exception))
        self.assertIn(checksum, str(error.exception))
        self.assertIn("Unreviewed DSMR sensor.py", str(error.exception))
        self.hass.config_entries.async_get_entry.assert_not_called()
        self.mock_get_registry.assert_not_called()
        self.registry.async_update_entity_platform.assert_not_called()
        self.hass.config_entries.async_forward_entry_setups.assert_not_awaited()

    async def test_custom_override_fails_before_migration(self):
        self.integration.is_built_in = False
        with patch("custom_components.dsmr_atomic.ha_const.__version__", "2026.12.2"):
            with self.assertRaisesRegex(
                ConfigEntryError,
                "built-in DSMR integration.*custom DSMR override",
            ):
                await async_setup_entry(self.hass, self.entry)
        self.integration.async_get_platform.assert_not_awaited()
        self.hass.config_entries.async_get_entry.assert_not_called()
        self.mock_get_registry.assert_not_called()
        self.registry.async_update_entity_platform.assert_not_called()
        self.hass.config_entries.async_forward_entry_setups.assert_not_awaited()

    def test_ci_release_is_in_reviewed_contract_matrix(self):
        expected_version = os.environ.get("EXPECTED_HOME_ASSISTANT_VERSION")
        expected_checksum = os.environ.get("EXPECTED_DSMR_SENSOR_SHA256")
        if expected_version is None or expected_checksum is None:
            self.skipTest("reviewed release matrix is not configured")
        core_sensor = importlib.import_module("homeassistant.components.dsmr.sensor")
        checksum = hashlib.sha256(Path(core_sensor.__file__).read_bytes()).hexdigest()
        self.assertEqual(ha_const.__version__, expected_version)
        self.assertEqual(checksum, expected_checksum)
        self.assertIn(expected_version, REVIEWED_DSMR_SENSOR_CONTRACTS[checksum])

    async def test_conflicting_registry_entries_fail_before_migration(self):
        self.registry.async_get_entity_id.side_effect = [
            "sensor.old_atomic", "sensor.other_atomic"
        ]
        with self.assertRaises(ConfigEntryError):
            await async_setup_entry(self.hass, self.entry)
        self.registry.async_update_entity_platform.assert_not_called()
        self.hass.config_entries.async_forward_entry_setups.assert_not_awaited()

    async def test_missing_source_fails_before_migration(self):
        self.hass.config_entries.async_get_entry.return_value = None
        with self.assertRaises(ConfigEntryError):
            await async_setup_entry(self.hass, self.entry)
        self.registry.async_update_entity_platform.assert_not_called()

    def test_tracker_is_identical_to_existing_publisher(self):
        root = Path(__file__).parents[2]
        self.assertEqual(
            (root / "build" / "homeassistant" / "atomic_sample.py").read_bytes(),
            (root / "custom_components" / "dsmr_atomic" / "atomic_sample.py").read_bytes(),
        )


class CoreReaderTests(SubscriberTests):
    async def test_real_core_reader_dispatches_only_accepted_telegrams(self):
        core = importlib.import_module("homeassistant.components.dsmr.sensor")
        self.source.data = {"dsmr_version": "5B", "port": "/dev/synthetic"}
        self.source.options = {"time_between_update": 0}
        self.source.runtime_data = SimpleNamespace(telegram=None, task=None)
        self.source.async_on_unload = Mock()
        self.hass.loop = asyncio.get_running_loop()
        self.hass.state = CoreState.running
        self.hass.is_running = True
        self.hass.bus.async_listen_once.return_value = Mock()
        closed = asyncio.Event()
        protocol = SimpleNamespace(wait_closed=closed.wait)
        transport = Mock()
        reader_callback = None

        async def open_reader(_port, _version, callback, **_kwargs):
            nonlocal reader_callback
            reader_callback = callback
            return transport, protocol

        with patch.object(core, "create_dsmr_reader", side_effect=open_reader), patch.object(
            core, "SENSORS", ()
        ), patch.object(core, "create_mbus_entities", return_value=iter(())):
            await core.async_setup_entry(self.hass, self.source, Mock())
            await asyncio.sleep(0)
            self.assertIsNotNone(reader_callback)
            parser = Mock()
            parser.parse.side_effect = InvalidChecksumError("synthetic")
            receiver = DSMRProtocol(Mock(), parser, reader_callback)
            receiver.handle_telegram("bad")
            self.assertFalse(self.sensor.available)
            now = datetime.now(timezone.utc)
            parser.parse.side_effect = None
            parser.parse.return_value = telegram(now)
            receiver.handle_telegram("valid")
            self.assertEqual(self.sensor.native_value, 1)
            self.assertEqual(self.sensor.extra_state_attributes["import_w"], 500)
            closed.set()
            await asyncio.sleep(0)
            self.assertFalse(self.sensor.available)
            self.source.runtime_data.task.cancel()
            await self.source.runtime_data.task


class RealHomeAssistantTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_loader_registry_reader_and_unload(self):
        from homeassistant import bootstrap, loader
        from homeassistant.config_entries import ConfigEntry
        from homeassistant.core import HomeAssistant
        from homeassistant.helpers.data_entry_flow import FlowManagerIndexView
        from homeassistant.helpers import entity_registry as er

        core = importlib.import_module("homeassistant.components.dsmr.sensor")
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory)
            hass = HomeAssistant(directory)
            loader.async_setup(hass)
            with patch.object(loader, "async_get_custom_components", AsyncMock(return_value={})):
                await bootstrap.async_from_config_dict({}, hass)
            shutil.copytree(
                Path(__file__).parents[2] / "custom_components" / "dsmr_atomic",
                config / "custom_components" / "dsmr_atomic",
            )
            loader.async_clear_custom_components_cache(hass)
            reader_callback = None
            connections = 0

            async def open_reader(_port, _version, callback, **_kwargs):
                nonlocal reader_callback, connections
                connections += 1
                reader_callback = callback
                closed = asyncio.Event()
                return Mock(close=Mock(side_effect=closed.set)), SimpleNamespace(
                    wait_closed=closed.wait
                )

            def entry(domain, entry_id, data):
                return ConfigEntry(
                    domain=domain,
                    entry_id=entry_id,
                    data=data,
                    options={"time_between_update": 0} if domain == "dsmr" else {},
                    source="user",
                    title=domain,
                    unique_id=entry_id,
                    version=1,
                    minor_version=1,
                    discovery_keys=MappingProxyType({}),
                    subentries_data=None,
                )

            source = entry(
                "dsmr", "synthetic_meter",
                {"dsmr_version": "5B", "port": "/dev/synthetic", "serial_id": None},
            )
            try:
                with patch.object(core, "create_dsmr_reader", side_effect=open_reader):
                    await hass.config_entries.async_add(source)
                    registry = er.async_get(hass)
                    old = registry.async_get_or_create(
                        "sensor", "dsmr", f"{source.entry_id}_atomic_grid_sample",
                        config_entry=source, suggested_object_id="dsmr_atomic_grid_sample",
                    )
                    flow = await hass.config_entries.flow.async_init(
                        "dsmr_atomic", context={"source": "user"}
                    )
                    self.assertEqual(flow["type"], "form")
                    form = FlowManagerIndexView(hass.config_entries.flow)._prepare_result_json(flow)
                    self.assertEqual(form["data_schema"][0]["type"], "select")
                    self.assertEqual(form["data_schema"][0]["options"][0][0], source.entry_id)
                    result = await hass.config_entries.flow.async_configure(
                        flow["flow_id"], {"dsmr_entry_id": source.entry_id}
                    )
                    self.assertEqual(result["type"], "create_entry")
                    subscriber = result["result"]
                    await asyncio.sleep(0)
                    self.assertEqual(source.state, ConfigEntryState.LOADED)
                    self.assertEqual(subscriber.state, ConfigEntryState.LOADED)
                    self.assertIsNotNone(reader_callback)
                    await hass.async_block_till_done()
                    migrated = registry.async_get(old.entity_id)
                    self.assertEqual(migrated.platform, "dsmr_atomic")
                    self.assertEqual(migrated.config_entry_id, subscriber.entry_id)
                    stamp = datetime.now(timezone.utc)
                    reader_callback(telegram(stamp))
                    await hass.async_block_till_done()
                    state = hass.states.get(old.entity_id)
                    self.assertEqual(state.state, "1")
                    self.assertEqual(state.attributes["import_w"], 500)
                    self.assertEqual(state.attributes["export_w"], 100)
                    await hass.config_entries.async_reload(source.entry_id)
                    await hass.async_block_till_done()
                    self.assertEqual(connections, 2)
                    self.assertEqual(hass.states.get(old.entity_id).state, "unavailable")
                    reader_callback(telegram(stamp))
                    await hass.async_block_till_done()
                    self.assertEqual(hass.states.get(old.entity_id).state, "unavailable")
                    reader_callback(telegram(stamp + timedelta(seconds=1)))
                    await hass.async_block_till_done()
                    self.assertEqual(hass.states.get(old.entity_id).state, "2")
                    await hass.config_entries.async_unload(source.entry_id)
                    await hass.async_block_till_done()
                    self.assertEqual(hass.states.get(old.entity_id).state, "unavailable")
                    await hass.config_entries.async_unload(subscriber.entry_id)
            finally:
                runtime_data = getattr(source, "runtime_data", None)
                if runtime_data is not None and runtime_data.task is not None:
                    runtime_data.task.cancel()
                if hass.is_running:
                    await hass.async_stop()


if __name__ == "__main__":
    unittest.main()
