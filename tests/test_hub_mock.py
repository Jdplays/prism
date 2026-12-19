"""Mocked-HA regression tests for the PRISM hub runtime.

These tests install minimal in-memory stubs for the Home Assistant modules the
hub imports. They require no Home Assistant package to be installed and keep
the pure core tests independent.
"""

from __future__ import annotations

import copy
import sys
import time as time_module
import types
import unittest
from enum import Enum
from types import SimpleNamespace
from unittest import mock

_FAKE_INSTALLED = False


def _module(name: str) -> types.ModuleType:
    module = types.ModuleType(name)
    if name in ("homeassistant", "homeassistant.components", "homeassistant.helpers"):
        module.__path__ = []
    sys.modules[name] = module
    return module


def _install_fake_ha() -> None:
    global _FAKE_INSTALLED
    if _FAKE_INSTALLED:
        return
    _FAKE_INSTALLED = True

    if "voluptuous" not in sys.modules:
        try:
            import voluptuous  # noqa: F401
        except ImportError:
            vol = _module("voluptuous")

            class Required:
                def __init__(self, key, default=None):
                    self.key = key
                    self.schema = key
                    self.default = default

                def __hash__(self):
                    return hash(self.key)

                def __eq__(self, other):
                    return self.key == getattr(other, "key", other)

            class Schema:
                def __init__(self, schema):
                    self.schema = schema

            vol.Required = Required
            vol.Optional = Required
            vol.Schema = Schema

    ha = _module("homeassistant")
    core = _module("homeassistant.core")
    core.callback = lambda func: func

    class HomeAssistant:
        pass

    core.HomeAssistant = HomeAssistant
    ha.core = core

    config_entries = _module("homeassistant.config_entries")

    class ConfigEntry:
        def __init__(self, entry_id="entry-1"):
            self.entry_id = entry_id

    class ConfigFlow:
        def __init_subclass__(cls, domain=None, **kwargs):
            super().__init_subclass__(**kwargs)
            cls.domain = domain

    config_entries.ConfigEntry = ConfigEntry
    config_entries.ConfigFlow = ConfigFlow
    ha.config_entries = config_entries

    helpers = _module("homeassistant.helpers")
    storage = _module("homeassistant.helpers.storage")

    class Store:
        def __init__(self, hass, version, key):
            self.hass = hass
            self.version = version
            self.key = key

        async def async_load(self):
            return self.hass._stored.get(self.key)

        async def async_save(self, data):
            if getattr(self.hass, "_fail_save", False):
                raise RuntimeError("storage failure")
            self.hass._stored[self.key] = data
            self.hass._saved.append(data)

    storage.Store = Store
    helpers.storage = storage

    event = _module("homeassistant.helpers.event")

    def async_track_state_change_event(hass, entity_ids, callback_func):
        key = tuple(entity_ids)
        hass.state_listeners[key] = callback_func

        def unsub():
            hass.state_listeners.pop(key, None)

        return unsub

    def async_track_time_interval(hass, callback_func, interval):
        hass.time_callback = callback_func
        hass.time_interval = interval

        def unsub():
            if hass.time_callback is callback_func:
                hass.time_callback = None

        return unsub

    event.async_track_state_change_event = async_track_state_change_event
    event.async_track_time_interval = async_track_time_interval
    helpers.event = event

    for registry_name in ("area_registry", "device_registry", "entity_registry"):
        registry_module = _module(f"homeassistant.helpers.{registry_name}")

        def _async_get(hass, _name=registry_name):
            return getattr(hass, f"_{_name}")

        registry_module.async_get = _async_get
        setattr(helpers, registry_name, registry_module)

    ha.helpers = helpers

    components = _module("homeassistant.components")
    ha.components = components

    bluetooth = _module("homeassistant.components.bluetooth")

    class BluetoothScanningMode(Enum):
        PASSIVE = "passive"
        ACTIVE = "active"

    def async_register_callback(hass, callback_func, matcher, mode):
        hass.ble_discovery = (callback_func, matcher, mode)

        def unsub():
            if hass.ble_discovery and hass.ble_discovery[0] is callback_func:
                hass.ble_discovery = None

        return unsub

    def async_register_advertisement_callback(hass, callback, address):
        # Mirrors the real HA signature: (hass, callback, address).
        if not callable(callback):
            raise TypeError("callback must be callable")
        if not isinstance(address, str) or not address:
            raise TypeError("address must be a non-empty string")
        hass.ble_adv[address] = callback

        def unsub():
            if hass.ble_adv.get(address) is callback:
                hass.ble_adv.pop(address, None)

        return unsub

    bluetooth.BluetoothScanningMode = BluetoothScanningMode
    bluetooth.async_register_callback = async_register_callback
    bluetooth.async_register_advertisement_callback = async_register_advertisement_callback
    components.bluetooth = bluetooth

    http = _module("homeassistant.components.http")

    class StaticPathConfig:
        def __init__(self, url_path, path, cache_headers=True):
            self.url_path = url_path
            self.path = path
            self.cache_headers = cache_headers

    http.StaticPathConfig = StaticPathConfig
    components.http = http

    panel_custom = _module("homeassistant.components.panel_custom")

    async def async_register_panel(hass, **kwargs):
        hass.panels.append(kwargs)

    panel_custom.async_register_panel = async_register_panel
    components.panel_custom = panel_custom

    frontend = _module("homeassistant.components.frontend")

    def async_remove_panel(hass, url_path):
        hass.panels = [
            panel
            for panel in hass.panels
            if panel.get("frontend_url_path") != url_path
        ]

    frontend.async_remove_panel = async_remove_panel
    components.frontend = frontend

    websocket_api = _module("homeassistant.components.websocket_api")

    class ActiveConnection:
        pass

    def websocket_command(schema):
        def decorator(func):
            func._prism_schema = schema
            return func

        return decorator

    def async_response(func):
        return func

    def async_register_command(hass, command):
        name = None
        for key, value in command._prism_schema.items():
            if getattr(key, "key", None) == "type" or getattr(key, "schema", None) == "type":
                name = value
                break
        hass.ws_commands[name] = command

    websocket_api.ActiveConnection = ActiveConnection
    websocket_api.websocket_command = websocket_command
    websocket_api.async_response = async_response
    websocket_api.async_register_command = async_register_command
    components.websocket_api = websocket_api


class FakeStates:
    def __init__(self):
        self._states: dict[str, SimpleNamespace] = {}

    def set(self, entity_id: str, value, attributes=None) -> None:
        self._states[entity_id] = SimpleNamespace(
            state=str(value), attributes=dict(attributes or {})
        )

    def remove(self, entity_id: str) -> None:
        self._states.pop(entity_id, None)

    def get(self, entity_id: str):
        return self._states.get(entity_id)

    def async_entity_ids(self, domain=None):
        return [
            entity_id
            for entity_id in self._states
            if domain is None or entity_id.startswith(f"{domain}.")
        ]

    def async_all(self, domain=None):
        return [self._states[eid] for eid in self.async_entity_ids(domain)]


class FakeHTTP:
    def __init__(self):
        self.static_paths = []

    async def async_register_static_paths(self, configs):
        self.static_paths.extend(configs)


class FakeHass:
    def __init__(self):
        self.data: dict = {}
        self._stored: dict = {"prism": {}}
        self._saved: list = []
        self._fail_save = False
        self.states = FakeStates()
        self.http = FakeHTTP()
        self.state_listeners: dict = {}
        self.time_callback = None
        self.time_interval = None
        self.ble_discovery = None
        self.ble_adv: dict = {}
        self.ws_commands: dict = {}
        self.panels: list = []
        self._area_registry = SimpleNamespace(
            async_list_areas=lambda: [
                SimpleNamespace(id="office", name="Office"),
                SimpleNamespace(id="hall", name="Hall"),
            ],
        )
        self._device_registry = SimpleNamespace(
            devices={},
            async_get=lambda device_id: None,
        )
        self._entity_registry = SimpleNamespace(entities={})
        self.config_entries = SimpleNamespace(async_entries=lambda domain: [])


class FakeConnection:
    def __init__(self, admin=True):
        self.user = SimpleNamespace(is_admin=admin)
        self.subscriptions = {}
        self.sent: list[tuple] = []

    def send_result(self, msg_id, result=None):
        self.sent.append(("result", msg_id, result))

    def send_event(self, msg_id, payload):
        self.sent.append(("event", msg_id, payload))

    def send_error(self, msg_id, code, message):
        self.sent.append(("error", msg_id, code, message))


ROOM_CONFIG = {
    "office": {
        "name": "Office",
        "polygon": [
            {"x": 0, "y": 0},
            {"x": 5000, "y": 0},
            {"x": 5000, "y": 5000},
            {"x": 0, "y": 5000},
        ],
        "sensors": [
            {
                "id": "radar_1",
                "x": 1000,
                "y": 1000,
                "rotation_degrees": 0,
                "entity_prefix": "epp_office",
                "target_count": 1,
            }
        ],
    }
}


class HubMockRegressionTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        _install_fake_ha()
        import custom_components.prism.hub as hub_module
        from custom_components.prism import websocket_api as prism_websocket_api

        cls.hub_module = hub_module
        cls.ws_api = prism_websocket_api

    async def asyncSetUp(self):
        self.hass = FakeHass()
        self.hub = self.hub_module.PrismHub(self.hass, "entry-1")
        self.hass.data.setdefault("prism", {})["hub"] = self.hub
        await self.hub.async_start()

    async def asyncTearDown(self):
        await self.hub.async_stop()

    def _set_valid_radar(self, x="300", y="1000", distance="1000"):
        self.hass.states.set("sensor.epp_office_target_1_x", x)
        self.hass.states.set("sensor.epp_office_target_1_y", y)
        self.hass.states.set("sensor.epp_office_target_1_distance", distance)

    PRIVATE_IRK = "00112233445566778899AABBCCDDEEFF"
    PRIVATE_KEY = f"PRIVATE_BLE:{PRIVATE_IRK}"

    def _configure_private_ble(
        self,
        *,
        irk=PRIVATE_IRK,
        title="BLE Device Tracker",
        name_by_user="Alice's Watch",
        device_name="Private BLE Device 001122",
        current_address="AA:BB:CC:DD:EE:10",
        state="home",
        with_entry=True,
        include_state=True,
    ):
        entries = []
        if with_entry:
            entries.append(
                SimpleNamespace(
                    entry_id="pble1",
                    domain="private_ble_device",
                    title=title,
                    data={"irk": irk},
                )
            )
        self.hass.config_entries = SimpleNamespace(
            async_entries=lambda domain: list(entries)
            if domain == "private_ble_device"
            else []
        )
        devices = {
            "pble_dev": SimpleNamespace(
                id="pble_dev",
                identifiers={("private_ble_device", irk)},
                config_entries={"pble1"},
                name=device_name,
                name_by_user=name_by_user,
            )
        }
        self.hass._device_registry = SimpleNamespace(
            devices=devices,
            async_get=lambda device_id: devices.get(device_id),
        )
        entities = {
            "device_tracker.alice_watch": SimpleNamespace(
                entity_id="device_tracker.alice_watch",
                domain="device_tracker",
                config_entry_id="pble1",
                device_id="pble_dev",
            )
        }
        self.hass._entity_registry = SimpleNamespace(entities=entities)
        if include_state:
            attributes = {}
            if current_address is not None:
                attributes["current_address"] = current_address
                attributes["source"] = "SCAN-1"
            self.hass.states.set(
                "device_tracker.alice_watch", state, attributes
            )
        else:
            self.hass.states.remove("device_tracker.alice_watch")

    async def test_ble_address_callback_uses_real_signature_and_records_ads(self):
        info = SimpleNamespace(
            address="AA:BB:CC:DD:EE:01",
            name="Phone",
            rssi=-60,
            source="SCAN-1",
        )
        discovery = self.hass.ble_discovery
        self.assertIsNotNone(discovery)
        discovery_callback, matcher, mode = discovery
        self.assertEqual(matcher, {"connectable": False})
        self.assertEqual(
            mode,
            self.hub_module.bluetooth_component.BluetoothScanningMode.PASSIVE,
        )
        discovery_callback(info, None)

        self.assertIn("AA:BB:CC:DD:EE:01", self.hass.ble_adv)
        self.assertIn(
            "AA:BB:CC:DD:EE:01", self.hub._ble_adv_unsubs
        )
        self.assertEqual(
            self.hub.ble.get_device("AA:BB:CC:DD:EE:01")["seen_count"], 1
        )

        # Discovery callbacks for an address with a live per-address callback
        # must not double count.
        discovery_callback(info, None)
        self.assertEqual(
            self.hub.ble.get_device("AA:BB:CC:DD:EE:01")["seen_count"], 1
        )

        adv_callback = self.hass.ble_adv["AA:BB:CC:DD:EE:01"]
        adv_callback(
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:01",
                name="Phone",
                rssi=-61,
                source="SCAN-1",
            )
        )
        self.assertEqual(
            self.hub.ble.get_device("AA:BB:CC:DD:EE:01")["seen_count"], 2
        )

    async def test_ble_registration_exception_scoped_and_retries(self):
        failing = "AA:BB:CC:DD:EE:02"
        registered = {}
        fail_first_attempt = [True]

        def register(hass, callback, address):
            if address == failing and fail_first_attempt[0]:
                fail_first_attempt[0] = False
                raise RuntimeError("transient registration failure")
            hass.ble_adv[address] = callback
            registered[address] = callback

            def unsub():
                if hass.ble_adv.get(address) is callback:
                    hass.ble_adv.pop(address, None)
                registered.pop(address, None)

            return unsub

        self.hub._bluetooth = SimpleNamespace(
            async_register_advertisement_callback=register
        )
        discovery_callback = self.hass.ble_discovery[0]
        failing_info = SimpleNamespace(
            address=failing,
            name="Watch",
            rssi=-60,
            source="SCAN-1",
        )
        discovery_callback(failing_info, None)
        self.assertEqual(
            self.hub.ble.get_device(failing)["seen_count"], 1
        )
        self.assertNotIn(failing, self.hub._ble_adv_unsubs)
        self.assertIsNone(self.hass.ble_adv.get(failing))
        self.assertIn(failing, self.hub._ble_adv_retry_after)

        # A failure for one address must not disable registering other addresses.
        other = "AA:BB:CC:DD:EE:03"
        discovery_callback(
            SimpleNamespace(
                address=other, name="Other", rssi=-60, source="SCAN-1"
            ),
            None,
        )
        self.assertIn(other, self.hub._ble_adv_unsubs)
        self.assertIn(other, self.hass.ble_adv)
        self.assertEqual(self.hub.ble.get_device(other)["seen_count"], 1)

        # During backoff the discovery fallback still records and counts ads.
        discovery_callback(
            SimpleNamespace(
                address=failing, name="Watch", rssi=-61, source="SCAN-1"
            ),
            None,
        )
        self.assertEqual(
            self.hub.ble.get_device(failing)["seen_count"], 2
        )

        # After the retry window, per-address registration is attempted again.
        self.hub._ble_adv_retry_after[failing] = 0.0
        discovery_callback(
            SimpleNamespace(
                address=failing, name="Watch", rssi=-62, source="SCAN-1"
            ),
            None,
        )
        self.assertIn(failing, self.hub._ble_adv_unsubs)
        self.assertIn(failing, self.hass.ble_adv)
        self.assertEqual(
            self.hub.ble.get_device(failing)["seen_count"], 3
        )
        self.hass.ble_adv[failing](
            SimpleNamespace(
                address=failing, name="Watch", rssi=-63, source="SCAN-1"
            )
        )
        self.assertEqual(
            self.hub.ble.get_device(failing)["seen_count"], 4
        )

        self.hub._stop_bluetooth()
        self.assertEqual(self.hub._ble_adv_unsubs, {})
        self.assertEqual(self.hub._ble_adv_retry_after, {})
        self.hub._bluetooth = self.hub_module.bluetooth_component
        self.hub._setup_bluetooth()

    async def test_ble_api_missing_reports_error_and_disables_ble(self):
        original_api = (
            self.hub_module.bluetooth_component.async_register_advertisement_callback
        )
        try:
            self.hub_module.bluetooth_component.async_register_advertisement_callback = None
            self.hub._stop_bluetooth()
            self.hub._setup_bluetooth()
            self.assertFalse(self.hub._ble_available)
            self.assertIn("2026.10", self.hub._ble_error or "")
            self.assertIsNone(self.hub._ble_discovery_unsub)
            self.assertEqual(self.hass.ble_discovery, None)
            bootstrap = self.hub.build_bootstrap()
            self.assertFalse(bootstrap["ble_available"])
            self.assertIn("2026.10", bootstrap["ble_error"] or "")
            payload = self.hub.build_ble_payload()
            self.assertFalse(payload["ble_available"])
        finally:
            self.hub_module.bluetooth_component.async_register_advertisement_callback = (
                original_api
            )
        self.hub._stop_bluetooth()
        self.hub._setup_bluetooth()
        self.assertTrue(self.hub._ble_available)
        self.assertIsNone(self.hub._ble_error)

    async def test_ble_prune_retains_callback_and_readdition(self):
        address = "AA:BB:CC:DD:EE:05"
        current = [1000.0]
        with mock.patch.object(
            self.hub_module.time, "time", side_effect=lambda: current[0]
        ):
            discovery_callback = self.hass.ble_discovery[0]
            discovery_callback(
                SimpleNamespace(
                    address=address, name="Sensor", rssi=-60, source="SCAN-1"
                ),
                None,
            )
            adv_callback = self.hass.ble_adv[address]
            current[0] = 1000.1
            adv_callback(
                SimpleNamespace(
                    address=address, name="Sensor", rssi=-61, source="SCAN-1"
                )
            )
            self.assertEqual(
                self.hub.ble.get_device(address)["seen_count"], 2
            )
            self.assertEqual(len(self.hub.build_ble_payload()["devices"]), 1)

            current[0] = 1400.0  # beyond default 300s retention
            await self.hub._async_tick()
            self.assertIsNone(self.hub.ble.get_device(address))
            # Subscription is retained across pruning so ads can recreate it.
            self.assertIn(address, self.hub._ble_adv_unsubs)
            self.assertIn(address, self.hass.ble_adv)
            self.assertNotIn(address, self.hub._ble_adv_retry_after)

            current[0] = 1400.1
            adv_callback(
                SimpleNamespace(
                    address=address, name="Sensor", rssi=-62, source="SCAN-1"
                )
            )
            self.assertEqual(
                self.hub.ble.get_device(address)["seen_count"], 1
            )
            self.assertEqual(len(self.hub.build_ble_payload()["devices"]), 0)
            current[0] = 1400.2
            adv_callback(
                SimpleNamespace(
                    address=address, name="Sensor", rssi=-63, source="SCAN-1"
                )
            )
            self.assertEqual(
                self.hub.ble.get_device(address)["seen_count"], 2
            )
            self.assertEqual(len(self.hub.build_ble_payload()["devices"]), 1)

    async def test_ble_aux_maps_are_pruned_and_bounded(self):
        address = "AA:BB:CC:DD:EE:09"
        self.hass.ble_discovery[0](
            SimpleNamespace(
                address=address, name="Sensor", rssi=-60, source="SCAN-1"
            ),
            None,
        )
        self.assertIn(address, self.hub._ble_adv_unsubs)
        self.assertIn(address, self.hub._ble_adv_last_used)

        now = time_module.time()
        self.hub._ble_adv_last_used["ORPHAN"] = now
        self.hub._ble_adv_retry_after["EXPIRED"] = now - 1.0
        self.hub._ble_adv_retry_after["FUTURE"] = now + 100.0
        await self.hub._async_tick()
        self.assertIn(address, self.hub._ble_adv_last_used)
        self.assertNotIn("ORPHAN", self.hub._ble_adv_last_used)
        self.assertNotIn("EXPIRED", self.hub._ble_adv_retry_after)
        self.assertIn("FUTURE", self.hub._ble_adv_retry_after)

        with mock.patch.object(self.hub_module, "_BLE_ADV_AUX_CAP", 2):
            for index in range(6):
                self.hub._ble_adv_retry_after[f"RETRY-{index}"] = now + 50 + index
            self.hub._prune_ble_adv_aux_maps(now)
            self.assertLessEqual(len(self.hub._ble_adv_retry_after), 2)
            self.assertTrue(self.hub._ble_adv_retry_after)

            self.hub._ble_adv_last_used.clear()
            for index in range(6):
                self.hub._ble_adv_last_used[address if index == 0 else f"USED-{index}"] = now + index
            self.hub._prune_ble_adv_aux_maps(now)
            self.assertLessEqual(len(self.hub._ble_adv_last_used), 2)
            self.assertIn(address, self.hub._ble_adv_last_used)

        # Eviction cleanup removes bookkeeping for evicted subscriptions.
        with mock.patch.object(self.hub_module, "_BLE_ADV_SUBSCRIPTION_CAP", 0):
            self.hub._enforce_ble_adv_subscription_cap()
            self.assertNotIn(address, self.hub._ble_adv_unsubs)
            self.assertNotIn(address, self.hub._ble_adv_last_used)
            self.assertNotIn(address, self.hub._ble_adv_retry_after)

    async def test_ble_tick_retries_due_registration_without_discovery_callback(self):
        address = "AA:BB:CC:DD:EE:0A"
        current = [5000.0]
        attempts = [0]
        fail_first = [True]

        def register(hass, callback, registered_address):
            attempts[0] += 1
            if registered_address == address and fail_first[0]:
                fail_first[0] = False
                raise RuntimeError("transient failure")
            hass.ble_adv[registered_address] = callback

            def unsub():
                if hass.ble_adv.get(registered_address) is callback:
                    hass.ble_adv.pop(registered_address, None)

            return unsub

        self.hub._bluetooth = SimpleNamespace(
            async_register_advertisement_callback=register
        )
        with mock.patch.object(
            self.hub_module.time, "time", side_effect=lambda: current[0]
        ):
            discovery = self.hass.ble_discovery[0]
            info = SimpleNamespace(
                address=address,
                name="Static Sensor",
                rssi=-65,
                source="SCAN-1",
            )
            discovery(info, None)
            self.assertEqual(attempts[0], 1)
            self.assertNotIn(address, self.hub._ble_adv_unsubs)
            self.assertEqual(
                self.hub._ble_adv_retry_after[address],
                5000.0 + self.hub_module._BLE_ADV_RETRY_SECONDS,
            )
            self.assertEqual(
                self.hub.ble.get_device(address)["seen_count"], 1
            )

            # Before the retry deadline the tick does not register again.
            current[0] = 5029.0
            await self.hub._async_tick()
            self.assertEqual(attempts[0], 1)
            self.assertNotIn(address, self.hub._ble_adv_unsubs)
            self.assertEqual(
                self.hub.ble.get_device(address)["seen_count"], 1
            )

            # Once due, the tick retries even without another discovery
            # callback, records cached info, and registers future ads.
            current[0] = 5030.1
            await self.hub._async_tick()
            self.assertEqual(attempts[0], 2)
            self.assertIn(address, self.hub._ble_adv_unsubs)
            self.assertIn(address, self.hass.ble_adv)
            self.assertNotIn(address, self.hub._ble_adv_retry_after)
            self.assertEqual(
                self.hub.ble.get_device(address)["seen_count"], 2
            )
            self.assertEqual(
                len(self.hub.build_ble_payload()["devices"]), 1
            )

            current[0] = 5030.2
            self.hass.ble_adv[address](
                SimpleNamespace(
                    address=address,
                    name="Static Sensor",
                    rssi=-66,
                    source="SCAN-1",
                )
            )
            self.assertEqual(
                self.hub.ble.get_device(address)["seen_count"], 3
            )

        self.hub._stop_bluetooth()
        self.hub._bluetooth = self.hub_module.bluetooth_component
        self.hub._setup_bluetooth()

    async def test_ble_tick_periodic_reconciliation_recovers_known_device(self):
        address = "AA:BB:CC:DD:EE:0B"
        info = SimpleNamespace(
            address=address, name="Static Device", rssi=-62, source="SCAN-1"
        )
        self.hub._bluetooth = SimpleNamespace(
            async_register_advertisement_callback=(
                self.hub_module.bluetooth_component.async_register_advertisement_callback
            ),
            async_discovered_service_info=lambda hass, connectable=False: [info],
        )
        self.hub._last_ble_reconcile_ts = 0.0
        now = time_module.time()
        with mock.patch.object(
            self.hub_module.time, "time", return_value=now
        ):
            await self.hub._async_tick()
        self.assertIn(address, self.hub._ble_adv_unsubs)
        self.assertIn(address, self.hass.ble_adv)
        self.assertEqual(self.hub.ble.get_device(address)["seen_count"], 1)
        self.assertGreaterEqual(self.hub._last_ble_reconcile_ts, now)

        self.hub._stop_bluetooth()
        self.hub._bluetooth = self.hub_module.bluetooth_component
        self.hub._setup_bluetooth()

    async def test_private_ble_rotating_addresses_resolve_to_single_identity(self):
        self._configure_private_ble()
        self.hub._invalidate_registry_caches()
        discovery = self.hass.ble_discovery[0]
        discovery(
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:10",
                name="Watch Ad Name",
                rssi=-60,
                source="SCAN-1",
            ),
            None,
        )
        record = self.hub.ble.get_device(self.PRIVATE_KEY)
        self.assertIsNotNone(record)
        self.assertEqual(record["name"], "Alice's Watch")
        self.assertEqual(record["current_address"], "AABBCCDDEE10")
        self.assertEqual(record["identity_type"], "private_ble_device")
        self.assertEqual(record["seen_count"], 1)
        self.assertIsNone(self.hub.ble.get_device("AA:BB:CC:DD:EE:10"))
        self.assertEqual(list(self.hub.ble.devices), [self.PRIVATE_KEY])

        # Second advertisement via the per-address callback reaches min_seen.
        self.hass.ble_adv["AA:BB:CC:DD:EE:10"](
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:10",
                name="Watch Ad Name",
                rssi=-59,
                source="SCAN-1",
            )
        )
        self.assertEqual(
            self.hub.ble.get_device(self.PRIVATE_KEY)["seen_count"], 2
        )
        payload = self.hub.build_ble_payload()
        self.assertEqual(len(payload["devices"]), 1)
        device = payload["devices"][0]
        self.assertEqual(device["address"], self.PRIVATE_KEY)
        self.assertEqual(device["name"], "Alice's Watch")
        self.assertEqual(device["current_address"], "AABBCCDDEE10")
        self.assertEqual(device["identity_type"], "private_ble_device")

        # Rotate the raw address via the HA tracker state and advertise from it.
        self.hass.states.set(
            "device_tracker.alice_watch",
            "home",
            {"current_address": "AA:BB:CC:DD:EE:11", "source": "SCAN-1"},
        )
        self.hub._invalidate_registry_caches()
        discovery(
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:11",
                name="Watch Ad Name",
                rssi=-61,
                source="SCAN-1",
            ),
            None,
        )
        record = self.hub.ble.get_device(self.PRIVATE_KEY)
        self.assertEqual(record["seen_count"], 3)
        self.assertEqual(record["current_address"], "AABBCCDDEE11")
        self.assertEqual(list(self.hub.ble.devices), [self.PRIVATE_KEY])
        self.assertIsNone(self.hub.ble.get_device("AA:BB:CC:DD:EE:11"))

        # A metadata/address change on the identity updates the stored record
        # and marks BLE dirty even without a new advertisement.
        self.hub._ble_dirty = False
        self.hass.states.set(
            "device_tracker.alice_watch",
            "home",
            {"current_address": "AA:BB:CC:DD:EE:12", "source": "SCAN-1"},
        )
        self.hub._refresh_private_ble_map(force=True)
        self.assertEqual(
            self.hub.ble.get_device(self.PRIVATE_KEY)["current_address"],
            "AABBCCDDEE12",
        )
        self.assertTrue(self.hub._ble_dirty)

        # An immediate unmapped rotated address triggers a throttled forced
        # registry refresh and still resolves to the canonical identity.
        self.hass.states.set(
            "device_tracker.alice_watch",
            "home",
            {"current_address": "AA:BB:CC:DD:EE:13", "source": "SCAN-1"},
        )
        discovery(
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:13",
                name="Watch Ad Name",
                rssi=-62,
                source="SCAN-1",
            ),
            None,
        )
        record = self.hub.ble.get_device(self.PRIVATE_KEY)
        self.assertEqual(record["seen_count"], 4)
        self.assertEqual(record["current_address"], "AABBCCDDEE13")
        self.assertEqual(list(self.hub.ble.devices), [self.PRIVATE_KEY])
        self.assertIsNone(self.hub.ble.get_device("AA:BB:CC:DD:EE:13"))

    async def test_private_ble_canonical_profile_labels_target(self):
        self._configure_private_ble()
        self.hub._invalidate_registry_caches()
        self._set_valid_radar()
        await self.hub.async_save_rooms(ROOM_CONFIG)
        await self.hub.async_save_settings(
            {"scanner_area_overrides": {"SCAN-1": "office"}}
        )
        await self.hub.async_save_profiles(
            [
                {
                    "id": "alice",
                    "name": "Alice",
                    "color": "#112233",
                    "devices": [
                        {
                            "address": self.PRIVATE_KEY,
                            "name": "Alice's Watch",
                            "main": True,
                        }
                    ],
                }
            ]
        )
        discovery = self.hass.ble_discovery[0]
        discovery(
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:10",
                name="Watch",
                rssi=-60,
                source="SCAN-1",
            ),
            None,
        )
        self.hass.ble_adv["AA:BB:CC:DD:EE:10"](
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:10",
                name="Watch",
                rssi=-59,
                source="SCAN-1",
            )
        )
        self.hub._refresh_all_sensors(time_module.time(), publish=False)
        state = self.hub.build_state_payload()
        targets = state["global_targets"]
        self.assertEqual(len(targets), 1)
        target = next(iter(targets.values()))
        self.assertEqual(target["profile_id"], "alice")
        self.assertEqual(target["profile_name"], "Alice")
        evidence = target["profile_evidence"]
        self.assertIsNotNone(evidence)
        evidence_device = evidence["devices"][0]
        self.assertEqual(evidence_device["address"], self.PRIVATE_KEY)
        self.assertEqual(evidence_device["device_name"], "Alice's Watch")

    async def test_private_ble_unavailable_missing_and_removed_are_graceful(self):
        # Unavailable tracker with stale current_address must not map.
        self._configure_private_ble(
            current_address="AA:BB:CC:DD:EE:21",
            state="unavailable",
        )
        self.hub._invalidate_registry_caches()
        discovery = self.hass.ble_discovery[0]
        discovery(
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:21",
                name="Watch",
                rssi=-60,
                source="SCAN-1",
            ),
            None,
        )
        self.assertIsNone(self.hub.ble.get_device(self.PRIVATE_KEY))
        self.assertIsNotNone(self.hub.ble.get_device("AA:BB:CC:DD:EE:21"))
        self.assertIsNone(
            self.hub.ble.get_device("AA:BB:CC:DD:EE:21")["identity_type"]
        )

        # Missing current_address attribute / missing state also not mapped.
        self._configure_private_ble(current_address=None)
        self.hub._invalidate_registry_caches()
        discovery(
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:22",
                name="Watch",
                rssi=-60,
                source="SCAN-1",
            ),
            None,
        )
        self.assertIsNone(self.hub.ble.get_device(self.PRIVATE_KEY))
        self.assertIsNotNone(self.hub.ble.get_device("AA:BB:CC:DD:EE:22"))

        self._configure_private_ble(
            current_address="AA:BB:CC:DD:EE:23", include_state=False
        )
        self.hub._invalidate_registry_caches()
        discovery(
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:23",
                name="Watch",
                rssi=-60,
                source="SCAN-1",
            ),
            None,
        )
        self.assertIsNone(self.hub.ble.get_device(self.PRIVATE_KEY))
        self.assertIsNotNone(self.hub.ble.get_device("AA:BB:CC:DD:EE:23"))

        # Removed config entry clears the mapping; normal devices stay raw.
        self._configure_private_ble(with_entry=False)
        self.hub._clear_private_ble_cache()
        self.assertEqual(
            self.hub._resolve_private_ble_identity("AA:BB:CC:DD:EE:10"), None
        )
        self.assertEqual(
            self.hub._private_ble_address_map, {}
        )
        discovery(
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:24",
                name="Normal",
                rssi=-60,
                source="SCAN-1",
            ),
            None,
        )
        normal = self.hub.ble.get_device("AA:BB:CC:DD:EE:24")
        self.assertIsNotNone(normal)
        self.assertEqual(normal["address"], "AA:BB:CC:DD:EE:24")
        self.assertEqual(normal["current_address"], "AA:BB:CC:DD:EE:24")
        self.assertIsNone(normal["identity_type"])

        # Missing config entry APIs / registry APIs are handled defensively.
        del self.hass.config_entries
        self.hass._device_registry = SimpleNamespace()
        self.hass._entity_registry = SimpleNamespace()
        self.hub._clear_private_ble_cache()
        self.assertIsNone(
            self.hub._resolve_private_ble_identity("AA:BB:CC:DD:EE:24")
        )
        self.hass.config_entries = SimpleNamespace(
            async_entries=lambda domain: (_ for _ in ()).throw(
                RuntimeError("config entries failed")
            )
        )
        self.hub._clear_private_ble_cache()
        self.assertIsNone(
            self.hub._resolve_private_ble_identity("AA:BB:CC:DD:EE:24")
        )

    async def test_private_ble_refresh_detection_names_and_throttling(self):
        entries_list = []
        calls = []

        def async_entries(domain):
            calls.append(domain)
            return list(entries_list)

        self.hass.config_entries = SimpleNamespace(async_entries=async_entries)
        self.hass._device_registry = SimpleNamespace(devices={})
        self.hass._entity_registry = SimpleNamespace(entities={})
        self.hub._clear_private_ble_cache()
        current = [3000.0]
        with mock.patch.object(
            self.hub_module.time, "time", side_effect=lambda: current[0]
        ):
            self.hub._refresh_private_ble_map(now=current[0])
            self.assertEqual(len(calls), 1)
            self.assertEqual(self.hub._private_ble_identities, {})

            # New entry within TTL is not detected until refresh TTL expires.
            entries_list.append(
                SimpleNamespace(
                    entry_id="pble1",
                    domain="private_ble_device",
                    title="BLE Device Tracker",
                    data={"irk": self.PRIVATE_IRK},
                )
            )
            self.hub._refresh_private_ble_map(now=current[0] + 0.2)
            self.assertEqual(len(calls), 1)
            self.assertEqual(self.hub._private_ble_identities, {})

            current[0] = (
                current[0]
                + self.hub_module._PRIVATE_BLE_REFRESH_TTL_SECONDS
                + 0.1
            )
            self.hub._refresh_private_ble_map(now=current[0])
            self.assertEqual(len(calls), 2)
            identity = self.hub._private_ble_identities[self.PRIVATE_KEY]
            self.assertEqual(identity["name"], "Private BLE 001122")
            self.assertIsNone(identity["current_address"])

            # Generic entry/device names fall back; user/entry names take precedence.
            self._configure_private_ble(
                title="Alice Watch",
                name_by_user=None,
                device_name="Private BLE Device 001122",
            )
            self.hub._refresh_private_ble_map(force=True)
            self.assertEqual(
                self.hub._private_ble_identities[self.PRIVATE_KEY]["name"],
                "Alice Watch",
            )

            self._configure_private_ble(
                title="BLE Device Tracker",
                name_by_user=None,
                device_name="Renamed Device",
            )
            self.hub._refresh_private_ble_map(force=True)
            self.assertEqual(
                self.hub._private_ble_identities[self.PRIVATE_KEY]["name"],
                "Renamed Device",
            )

            self._configure_private_ble(
                title="Entry Name",
                name_by_user="Alice's Watch",
                device_name="Device Name",
            )
            self.hub._refresh_private_ble_map(force=True)
            self.assertEqual(
                self.hub._private_ble_identities[self.PRIVATE_KEY]["name"],
                "Alice's Watch",
            )

            # On-demand refresh for unmapped ads is throttled by the same TTL.
            original_async_entries = self.hass.config_entries.async_entries

            def counted_entries(domain):
                calls.append(domain)
                return original_async_entries(domain)

            self.hass.config_entries = SimpleNamespace(
                async_entries=counted_entries
            )
            discovery = self.hass.ble_discovery[0]
            calls.clear()
            current[0] += 10.0
            self.hub._clear_private_ble_cache()
            discovery(
                SimpleNamespace(
                    address="AA:BB:CC:DD:EE:30",
                    name="Normal",
                    rssi=-60,
                    source="SCAN-1",
                ),
                None,
            )
            self.assertEqual(len(calls), 1)
            discovery(
                SimpleNamespace(
                    address="AA:BB:CC:DD:EE:31",
                    name="Normal",
                    rssi=-60,
                    source="SCAN-1",
                ),
                None,
            )
            self.assertEqual(len(calls), 1)
            current[0] += (
                self.hub_module._PRIVATE_BLE_REFRESH_TTL_SECONDS + 0.1
            )
            discovery(
                SimpleNamespace(
                    address="AA:BB:CC:DD:EE:32",
                    name="Normal",
                    rssi=-60,
                    source="SCAN-1",
                ),
                None,
            )
            self.assertEqual(len(calls), 2)

    async def test_private_ble_multiple_entries_lowercase_irk_and_collision_safe(self):
        irk_a = "00112233445566778899aabbccddeeff"
        irk_b = "ffeeddccbbaa99887766554433221100"
        entries = [
            SimpleNamespace(
                entry_id="pble_b",
                domain="private_ble_device",
                title="Bob Watch",
                data={"irk": irk_b.upper()},
            ),
            SimpleNamespace(
                entry_id="pble_a",
                domain="private_ble_device",
                title="Alice Watch",
                data={"irk": f" {irk_a} "},
            ),
        ]
        self.hass.config_entries = SimpleNamespace(
            async_entries=lambda domain: list(entries)
            if domain == "private_ble_device"
            else []
        )
        devices = {
            "dev_a": SimpleNamespace(
                id="dev_a",
                identifiers={("private_ble_device", irk_a.lower())},
                config_entries={"pble_a"},
                name="Private BLE Device 001122",
                name_by_user=None,
            ),
            "dev_b": SimpleNamespace(
                id="dev_b",
                identifiers={("private_ble_device", irk_b.lower())},
                config_entries={"pble_b"},
                name="Private BLE Device ffeedd",
                name_by_user=None,
            ),
        }
        self.hass._device_registry = SimpleNamespace(
            devices=devices, async_get=lambda device_id: devices.get(device_id)
        )
        entities = {
            "device_tracker.alice": SimpleNamespace(
                entity_id="device_tracker.alice",
                domain="device_tracker",
                config_entry_id="pble_a",
                device_id="dev_a",
            ),
            "device_tracker.bob": SimpleNamespace(
                entity_id="device_tracker.bob",
                domain="device_tracker",
                config_entry_id="pble_b",
                device_id="dev_b",
            ),
        }
        self.hass._entity_registry = SimpleNamespace(entities=entities)
        self.hass.states.set(
            "device_tracker.alice",
            "home",
            {"current_address": "aa:bb:cc:dd:ee:01"},
        )
        self.hass.states.set(
            "device_tracker.bob",
            "not_home",
            {"current_address": "AA-BB-CC-DD-EE-02"},
        )
        self.hub._invalidate_registry_caches()
        discovery = self.hass.ble_discovery[0]
        discovery(
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:01",
                name="Ad A",
                rssi=-60,
                source="SCAN-1",
            ),
            None,
        )
        discovery(
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:02",
                name="Ad B",
                rssi=-61,
                source="SCAN-1",
            ),
            None,
        )
        key_a = f"PRIVATE_BLE:{irk_a.upper()}"
        key_b = f"PRIVATE_BLE:{irk_b.upper()}"
        self.assertEqual(sorted(self.hub.ble.devices), [key_a, key_b])
        self.assertEqual(self.hub.ble.get_device(key_a)["name"], "Alice Watch")
        self.assertEqual(self.hub.ble.get_device(key_b)["name"], "Bob Watch")
        self.assertEqual(
            self.hub.ble.get_device(key_a)["current_address"], "AABBCCDDEE01"
        )
        self.assertEqual(
            self.hub.ble.get_device(key_b)["current_address"], "AABBCCDDEE02"
        )

        # Two private entries reporting the same current address must not
        # ambiguously map raw advertisements to either canonical identity.
        self.hass.states.set(
            "device_tracker.alice",
            "home",
            {"current_address": "AA:BB:CC:DD:EE:99"},
        )
        self.hass.states.set(
            "device_tracker.bob",
            "home",
            {"current_address": "AA:BB:CC:DD:EE:99"},
        )
        self.hub._refresh_private_ble_map(force=True)
        self.assertEqual(self.hub._private_ble_address_map, {})
        discovery(
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:99",
                name="Ambiguous",
                rssi=-60,
                source="SCAN-1",
            ),
            None,
        )
        self.assertIsNotNone(self.hub.ble.get_device("AA:BB:CC:DD:EE:99"))
        self.assertIsNone(
            self.hub.ble.get_device("AA:BB:CC:DD:EE:99")["identity_type"]
        )
        self.assertEqual(
            self.hub.ble.get_device(key_a)["seen_count"], 1
        )

    async def test_private_ble_rename_rotation_tick_events_and_stop_cleanup(self):
        self._configure_private_ble(
            name_by_user="Old Watch",
            current_address="AA:BB:CC:DD:EE:10",
        )
        self.hub._invalidate_registry_caches()
        discovery = self.hass.ble_discovery[0]
        discovery(
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:10",
                name="Ad Name",
                rssi=-60,
                source="SCAN-1",
            ),
            None,
        )
        self.hass.ble_adv["AA:BB:CC:DD:EE:10"](
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:10",
                name="Ad Name",
                rssi=-59,
                source="SCAN-1",
            )
        )
        events: list[dict] = []
        unsub = self.hub.add_ble_listener(events.append)
        try:
            self.hub._last_ble_publish_ts = 0.0
            await self.hub._async_tick()
            self.assertEqual(len(events), 1)
            self.assertEqual(events[-1]["devices"][0]["name"], "Old Watch")

            # A device rename propagates through the tick refresh into the
            # broadcast event and bootstrap payload even without a new ad.
            self.hass._device_registry.devices["pble_dev"].name_by_user = "New Watch"
            self.hub._invalidate_registry_caches()
            self.hub._last_ble_publish_ts = 0.0
            await self.hub._async_tick()
            self.assertEqual(len(events), 2)
            self.assertEqual(events[-1]["devices"][0]["name"], "New Watch")
            self.assertEqual(
                self.hub.ble.get_device(self.PRIVATE_KEY)["seen_count"], 2
            )
            bootstrap = self.hub.build_bootstrap()
            self.assertEqual(bootstrap["ble_devices"][0]["name"], "New Watch")

            # A tracker current_address rotation propagates without a new ad.
            self.hass.states.set(
                "device_tracker.alice_watch",
                "home",
                {"current_address": "AA:BB:CC:DD:EE:11", "source": "SCAN-1"},
            )
            self.hub._invalidate_registry_caches()
            self.hub._last_ble_publish_ts = 0.0
            await self.hub._async_tick()
            self.assertEqual(len(events), 3)
            self.assertEqual(
                events[-1]["devices"][0]["current_address"], "AABBCCDDEE11"
            )
            self.assertEqual(
                self.hub.build_bootstrap()["ble_devices"][0]["current_address"],
                "AABBCCDDEE11",
            )
        finally:
            unsub()

        self.hub._stop_bluetooth()
        self.assertEqual(self.hub._private_ble_identities, {})
        self.assertEqual(self.hub._private_ble_address_map, {})
        self.assertIsNone(self.hub._private_ble_last_refresh_ts)
        self.assertIsNone(self.hub._private_ble_last_ondemand_refresh_ts)

    async def test_private_ble_canonical_prune_keeps_raw_callback_and_readds(self):
        self._configure_private_ble(current_address="AA:BB:CC:DD:EE:10")
        self.hub._invalidate_registry_caches()
        discovery = self.hass.ble_discovery[0]
        discovery(
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:10",
                name="Ad",
                rssi=-60,
                source="SCAN-1",
            ),
            None,
        )
        self.hass.ble_adv["AA:BB:CC:DD:EE:10"](
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:10",
                name="Ad",
                rssi=-59,
                source="SCAN-1",
            )
        )
        self.assertEqual(
            len(self.hub.build_ble_payload()["devices"]), 1
        )
        removed = self.hub.ble.prune(time_module.time() + 1000.0)
        self.assertEqual(removed, {self.PRIVATE_KEY})
        self.assertIn("AA:BB:CC:DD:EE:10", self.hub._ble_adv_unsubs)
        self.hub._invalidate_registry_caches()
        self.hass.ble_adv["AA:BB:CC:DD:EE:10"](
            SimpleNamespace(
                address="AA:BB:CC:DD:EE:10",
                name="Ad",
                rssi=-61,
                source="SCAN-1",
            )
        )
        record = self.hub.ble.get_device(self.PRIVATE_KEY)
        self.assertIsNotNone(record)
        self.assertEqual(record["seen_count"], 1)
        self.assertEqual(list(self.hub.ble.devices), [self.PRIVATE_KEY])

    async def test_private_ble_raw_fallback_reconciled_on_resolve_and_rotation(self):
        raw_a = "AA:BB:CC:DD:EE:10"
        raw_b = "AA:BB:CC:DD:EE:11"
        self._configure_private_ble(
            current_address=raw_a, state="unavailable"
        )
        self.hub._invalidate_registry_caches()
        discovery = self.hass.ble_discovery[0]
        discovery(
            SimpleNamespace(
                address=raw_a, name="Watch", rssi=-60, source="SCAN-1"
            ),
            None,
        )
        self.hass.ble_adv[raw_a](
            SimpleNamespace(
                address=raw_a, name="Watch", rssi=-59, source="SCAN-1"
            )
        )
        raw_record = self.hub.ble.get_device(raw_a)
        self.assertIsNotNone(raw_record)
        self.assertEqual(raw_record["seen_count"], 2)
        self.assertIsNone(self.hub.ble.get_device(self.PRIVATE_KEY))
        self.assertIn(raw_a, self.hub._last_ble_ad)
        self.assertIn(raw_a, self.hub._ble_service_info_cache)
        self.assertIn(raw_a, self.hub._ble_adv_unsubs)

        # Mapping resolves the same raw address: refresh sweeps/migrates raw row.
        self._configure_private_ble(current_address=raw_a, state="home")
        self.hub._invalidate_registry_caches()
        self.hub._ble_dirty = False
        self.hub._refresh_private_ble_map(force=True)
        self.assertIsNone(self.hub.ble.get_device(raw_a))
        record = self.hub.ble.get_device(self.PRIVATE_KEY)
        self.assertIsNotNone(record)
        self.assertEqual(record["seen_count"], 2)
        self.assertEqual(record["name"], "Alice's Watch")
        self.assertEqual(record["current_address"], "AABBCCDDEE10")
        self.assertEqual(record["identity_type"], "private_ble_device")
        self.assertTrue(self.hub._ble_dirty)
        self.assertNotIn(raw_a, self.hub._last_ble_ad)
        self.assertNotIn(raw_a, self.hub._ble_service_info_cache)
        self.assertIn(raw_a, self.hub._ble_adv_unsubs)

        # Rotate while tracker is unavailable: raw fallback B appears alongside
        # the canonical record, then is removed when the mapping recovers.
        self._configure_private_ble(
            current_address=raw_a, state="unavailable"
        )
        self.hub._invalidate_registry_caches()
        discovery(
            SimpleNamespace(
                address=raw_b, name="Watch", rssi=-61, source="SCAN-1"
            ),
            None,
        )
        self.assertIsNotNone(self.hub.ble.get_device(raw_b))
        self.assertIsNotNone(self.hub.ble.get_device(self.PRIVATE_KEY))
        self._configure_private_ble(current_address=raw_b, state="home")
        self.hub._invalidate_registry_caches()
        self.hub._refresh_private_ble_map(force=True)
        self.assertIsNone(self.hub.ble.get_device(raw_b))
        self.assertEqual(list(self.hub.ble.devices), [self.PRIVATE_KEY])
        record = self.hub.ble.get_device(self.PRIVATE_KEY)
        # Canonical sightings (2) plus the raw fallback sighting (1) merge.
        self.assertEqual(record["seen_count"], 3)
        self.assertEqual(record["current_address"], "AABBCCDDEE11")
        self.assertIn(raw_b, self.hub._ble_adv_unsubs)

        # Fallback -> direct ad resolution without manual refresh also removes
        # the old raw row and clears raw caches/dedupe.
        self.hub.ble.devices.clear()
        self.hub._clear_private_ble_cache()
        self._configure_private_ble(
            current_address=raw_a, state="unavailable"
        )
        self.hub._invalidate_registry_caches()
        self.hass.ble_adv[raw_a](
            SimpleNamespace(
                address=raw_a, name="Watch", rssi=-62, source="SCAN-1"
            )
        )
        self.assertIsNotNone(self.hub.ble.get_device(raw_a))
        self.hub._last_ble_ad[raw_a] = (((-62, "SCAN-1"), time_module.time()))
        self._configure_private_ble(current_address=raw_a, state="home")
        self.hub._invalidate_registry_caches()
        self.hass.ble_adv[raw_a](
            SimpleNamespace(
                address=raw_a, name="Watch", rssi=-61, source="SCAN-1"
            )
        )
        self.assertIsNone(self.hub.ble.get_device(raw_a))
        self.assertIsNotNone(self.hub.ble.get_device(self.PRIVATE_KEY))
        self.assertEqual(list(self.hub.ble.devices), [self.PRIVATE_KEY])
        # The just-recorded raw address dedupe entry is preserved, while stale
        # raw service-info cache entries are still cleared.
        self.assertIn(raw_a, self.hub._last_ble_ad)
        self.assertNotIn(raw_a, self.hub._ble_service_info_cache)

    async def test_private_ble_entry_removal_cleanup_and_readd(self):
        raw_a = "AA:BB:CC:DD:EE:10"
        self._configure_private_ble(current_address=raw_a)
        self.hub._invalidate_registry_caches()
        discovery = self.hass.ble_discovery[0]
        discovery(
            SimpleNamespace(
                address=raw_a, name="Watch", rssi=-60, source="SCAN-1"
            ),
            None,
        )
        self.hass.ble_adv[raw_a](
            SimpleNamespace(
                address=raw_a, name="Watch", rssi=-59, source="SCAN-1"
            )
        )
        self.assertIsNotNone(self.hub.ble.get_device(self.PRIVATE_KEY))
        self.assertIn("AABBCCDDEE10", self.hub._private_ble_known_addresses[self.PRIVATE_KEY])
        self.assertIn(raw_a, self.hub._last_ble_ad)
        self.assertIn(raw_a, self.hub._ble_service_info_cache)

        self._configure_private_ble(with_entry=False)
        self.hub._ble_dirty = False
        self.hub._refresh_private_ble_map(force=True)
        self.assertEqual(self.hub.ble.devices, {})
        self.assertTrue(self.hub._ble_dirty)
        self.assertEqual(self.hub._private_ble_identities, {})
        self.assertEqual(self.hub._private_ble_address_map, {})
        self.assertNotIn(self.PRIVATE_KEY, self.hub._private_ble_known_addresses)
        self.assertNotIn(raw_a, self.hub._last_ble_ad)
        self.assertNotIn(raw_a, self.hub._ble_service_info_cache)
        self.assertIn(raw_a, self.hub._ble_adv_unsubs)

        # Re-adding the entry works and does not resurrect raw duplicates.
        raw_b = "AA:BB:CC:DD:EE:11"
        self._configure_private_ble(current_address=raw_b)
        self.hub._invalidate_registry_caches()
        discovery(
            SimpleNamespace(
                address=raw_b, name="Watch", rssi=-60, source="SCAN-1"
            ),
            None,
        )
        record = self.hub.ble.get_device(self.PRIVATE_KEY)
        self.assertIsNotNone(record)
        self.assertEqual(record["current_address"], "AABBCCDDEE11")
        self.assertIsNone(self.hub.ble.get_device(raw_b))
        self.assertEqual(list(self.hub.ble.devices), [self.PRIVATE_KEY])

    async def test_private_ble_prune_cleans_raw_caches_and_dedupe_bound(self):
        raw_a = "AA:BB:CC:DD:EE:10"
        self._configure_private_ble(current_address=raw_a)
        self.hub._invalidate_registry_caches()
        discovery = self.hass.ble_discovery[0]
        discovery(
            SimpleNamespace(
                address=raw_a, name="Watch", rssi=-60, source="SCAN-1"
            ),
            None,
        )
        self.hass.ble_adv[raw_a](
            SimpleNamespace(
                address=raw_a, name="Watch", rssi=-59, source="SCAN-1"
            )
        )
        self.assertIn(raw_a, self.hub._last_ble_ad)
        self.assertIn(raw_a, self.hub._ble_service_info_cache)
        future = time_module.time() + 1000.0
        with mock.patch.object(
            self.hub_module.time, "time", return_value=future
        ):
            await self.hub._async_tick()
        self.assertIsNone(self.hub.ble.get_device(self.PRIVATE_KEY))
        self.assertNotIn(raw_a, self.hub._last_ble_ad)
        self.assertNotIn(raw_a, self.hub._ble_service_info_cache)
        self.assertIn(raw_a, self.hub._ble_adv_unsubs)
        with mock.patch.object(
            self.hub_module.time, "time", return_value=future + 1.0
        ):
            self.hass.ble_adv[raw_a](
                SimpleNamespace(
                    address=raw_a, name="Watch", rssi=-61, source="SCAN-1"
                )
            )
        record = self.hub.ble.get_device(self.PRIVATE_KEY)
        self.assertIsNotNone(record)
        self.assertEqual(record["seen_count"], 1)
        self.assertEqual(list(self.hub.ble.devices), [self.PRIVATE_KEY])

        # Dedupe entries are directly aged/capped alongside aux maps.
        now = 1000.0
        self.hub._last_ble_ad = {
            "STALE": (((-60, "s")), now - 1.0),
            "FRESH": (((-60, "s")), now - 0.01),
        }
        self.hub._prune_ble_adv_aux_maps(now)
        self.assertNotIn("STALE", self.hub._last_ble_ad)
        self.assertIn("FRESH", self.hub._last_ble_ad)
        with mock.patch.object(self.hub_module, "_BLE_ADV_AUX_CAP", 2):
            for index in range(5):
                self.hub._last_ble_ad[f"A{index}"] = (
                    ((-60, "s")),
                    now - 0.02 + index * 0.001,
                )
            self.hub._prune_ble_adv_aux_maps(now)
            self.assertLessEqual(len(self.hub._last_ble_ad), 2)

    async def test_private_ble_no_registry_scans_without_valid_entries(self):
        self.hub._private_ble_identities = {}
        self.hub._private_ble_address_map = {}
        self.hub._private_ble_known_addresses = {}
        invalid_entries = [
            SimpleNamespace(
                entry_id="bad1",
                domain="private_ble_device",
                data={"irk": "junk00112233445566778899aabbccddeeff"},
            ),
            SimpleNamespace(
                entry_id="bad2",
                domain="private_ble_device",
                data={"irk": "short"},
            ),
            SimpleNamespace(
                entry_id="bad3",
                domain="private_ble_device",
                data={},
            ),
        ]
        self.hass.config_entries = SimpleNamespace(
            async_entries=lambda domain: list(invalid_entries)
        )
        with mock.patch.object(
            self.hub_module.er,
            "async_get",
            side_effect=AssertionError("entity registry touched"),
        ), mock.patch.object(
            self.hub_module.dr,
            "async_get",
            side_effect=AssertionError("device registry touched"),
        ):
            self.hub._refresh_private_ble_map(force=True)
        self.assertEqual(self.hub._private_ble_identities, {})
        self.assertEqual(self.hub._private_ble_address_map, {})

        self.hass.config_entries = SimpleNamespace(
            async_entries=lambda domain: []
        )
        with mock.patch.object(
            self.hub_module.er,
            "async_get",
            side_effect=AssertionError("entity registry touched"),
        ), mock.patch.object(
            self.hub_module.dr,
            "async_get",
            side_effect=AssertionError("device registry touched"),
        ):
            self.hub._refresh_private_ble_map(force=True)
        self.assertEqual(self.hub._private_ble_identities, {})
        self.assertEqual(self.hub._private_ble_address_map, {})

        # Disabled/absent Bluetooth skips even non-forced refresh work.
        self.hub._bluetooth = None
        self.hub._ble_available = False
        self.hub._private_ble_last_refresh_ts = None
        self.hass.config_entries = SimpleNamespace(
            async_entries=lambda domain: (_ for _ in ()).throw(
                AssertionError("config entries touched")
            )
        )
        self.hub._refresh_private_ble_map()

    async def test_private_ble_normalize_irk_strict_and_separators(self):
        normalize = self.hub_module._normalize_irk
        expected = "00112233445566778899AABBCCDDEEFF"
        for value in (
            expected.lower(),
            f" {expected.lower()} ",
            f"irk:{expected}",
            f"IRK : {expected[:8]}-{expected[8:12]}-{expected[12:16]}-{expected[16:20]}-{expected[20:]}",
            "00:11:22:33:44:55:66:77:88:99:aa:bb:cc:dd:ee:ff",
            "00 11 22 33 44 55 66 77 88 99 aa bb cc dd ee ff",
        ):
            self.assertEqual(normalize(value), expected)
        for value in (
            f"junk{expected}",
            f"{expected}junk",
            f"zz{expected}",
            "00112233445566778899aabbccddeezz",
            "00112233445566778899aabbccddee",
            "00112233445566778899aabbccddeeff00",
            None,
            123,
        ):
            self.assertEqual(normalize(value), "")

    async def test_private_ble_transient_config_entries_error_preserves_identity(self):
        raw_a = "AA:BB:CC:DD:EE:10"
        raw_b = "AA:BB:CC:DD:EE:11"
        self._configure_private_ble(current_address=raw_a)
        self.hub._invalidate_registry_caches()
        discovery = self.hass.ble_discovery[0]
        discovery(
            SimpleNamespace(
                address=raw_a, name="Watch", rssi=-60, source="SCAN-1"
            ),
            None,
        )
        self.hass.ble_adv[raw_a](
            SimpleNamespace(
                address=raw_a, name="Watch", rssi=-59, source="SCAN-1"
            )
        )
        self.assertIsNotNone(self.hub.ble.get_device(self.PRIVATE_KEY))
        self.assertIn(
            "AABBCCDDEE10",
            self.hub._private_ble_known_addresses[self.PRIVATE_KEY],
        )
        self.assertEqual(
            self.hub._private_ble_address_map, {"AABBCCDDEE10": self.PRIVATE_KEY}
        )

        # config_entries API exception must not be treated as "all removed".
        self.hass.config_entries = SimpleNamespace(
            async_entries=lambda domain: (_ for _ in ()).throw(
                RuntimeError("transient config entries failure")
            )
        )
        self.hub._invalidate_registry_caches()
        self.hub._ble_dirty = False
        self.hub._refresh_private_ble_map(force=True)
        self.assertIsNotNone(self.hub.ble.get_device(self.PRIVATE_KEY))
        self.assertEqual(
            self.hub.ble.get_device(self.PRIVATE_KEY)["seen_count"], 2
        )
        self.assertIn(self.PRIVATE_KEY, self.hub._private_ble_identities)
        self.assertEqual(
            self.hub._private_ble_address_map, {"AABBCCDDEE10": self.PRIVATE_KEY}
        )
        self.assertIn(
            "AABBCCDDEE10",
            self.hub._private_ble_known_addresses[self.PRIVATE_KEY],
        )
        self.assertFalse(self.hub._ble_dirty)

        # Malformed/None API result also skips cleanup rather than deleting.
        for malformed in (None, 42, "not-a-list", {"bad": "mapping"}):
            self.hass.config_entries = SimpleNamespace(
                async_entries=lambda domain, value=malformed: value
            )
            self.hub._invalidate_registry_caches()
            self.hub._refresh_private_ble_map(force=True)
            self.assertIsNotNone(self.hub.ble.get_device(self.PRIVATE_KEY))
            self.assertIn(self.PRIVATE_KEY, self.hub._private_ble_identities)

        # Recovery: valid empty list is authoritative and cleans up, while a
        # restored valid entry/rotation rebuilds mapping normally.
        self._configure_private_ble(current_address=raw_b)
        self.hub._invalidate_registry_caches()
        self.hub._refresh_private_ble_map(force=True)
        self.assertIsNotNone(self.hub.ble.get_device(self.PRIVATE_KEY))
        self.assertEqual(
            self.hub.ble.get_device(self.PRIVATE_KEY)["current_address"],
            "AABBCCDDEE11",
        )
        self.assertEqual(
            self.hub._private_ble_address_map, {"AABBCCDDEE11": self.PRIVATE_KEY}
        )
        self.hass.config_entries = SimpleNamespace(
            async_entries=lambda domain: []
        )
        self.hub._invalidate_registry_caches()
        self.hub._refresh_private_ble_map(force=True)
        self.assertIsNone(self.hub.ble.get_device(self.PRIVATE_KEY))
        self.assertEqual(self.hub._private_ble_identities, {})

    async def test_private_ble_record_dedupe_preserved_after_resolve(self):
        raw_a = "AA:BB:CC:DD:EE:10"
        current = [6000.0]
        with mock.patch.object(
            self.hub_module.time, "time", side_effect=lambda: current[0]
        ):
            self._configure_private_ble(
                current_address=raw_a, state="unavailable"
            )
            self.hub._invalidate_registry_caches()
            discovery = self.hass.ble_discovery[0]
            discovery(
                SimpleNamespace(
                    address=raw_a, name="Watch", rssi=-62, source="SCAN-1"
                ),
                None,
            )
            self.assertIsNotNone(self.hub.ble.get_device(raw_a))
            self._configure_private_ble(current_address=raw_a, state="home")
            self.hub._invalidate_registry_caches()
            current[0] = 6001.0
            self.hass.ble_adv[raw_a](
                SimpleNamespace(
                    address=raw_a, name="Watch", rssi=-61, source="SCAN-1"
                )
            )
            record = self.hub.ble.get_device(self.PRIVATE_KEY)
            self.assertIsNotNone(record)
            self.assertEqual(record["seen_count"], 2)
            self.assertIsNone(self.hub.ble.get_device(raw_a))
            self.assertIn(raw_a, self.hub._last_ble_ad)
            # Same address/rssi/source inside the 30ms dedupe window is ignored.
            current[0] = 6001.005
            self.hass.ble_adv[raw_a](
                SimpleNamespace(
                    address=raw_a, name="Watch", rssi=-61, source="SCAN-1"
                )
            )
            self.assertEqual(
                self.hub.ble.get_device(self.PRIVATE_KEY)["seen_count"], 2
            )
            self.assertEqual(list(self.hub.ble.devices), [self.PRIVATE_KEY])

    async def test_registry_views_supported_without_deprecated_access(self):
        class StrictRegistryView:
            def __init__(self, values):
                self._values = list(values)

            def __iter__(self):
                return iter(self._values)

            @property
            def items(self):
                raise AssertionError("deprecated view.items accessed")

            @property
            def values(self):
                raise AssertionError("deprecated view.values accessed")

        class StrictDevice:
            def __init__(self):
                self.id = "strict_dev"
                self.area_id = "office"
                self.identifiers = {
                    ("private_ble_device", self_irk),
                    ("esphome", "strict-proxy"),
                }
                self.connections = {("bluetooth", "AA:BB:CC:DD:EE:77")}
                self.name = "Private BLE Device 001122"
                self.name_by_user = "Strict Watch"
                self.config_entry_id = "ce_strict"

            @property
            def config_entries(self):
                raise AssertionError("deprecated device.config_entries accessed")

        class StrictEntity:
            def __init__(self):
                self.entity_id = "device_tracker.strict_watch"
                self.domain = "device_tracker"
                self.config_entry_id = "pble1"
                self.device_id = "strict_dev"

        self_irk = self.PRIVATE_IRK
        strict_device = StrictDevice()
        strict_device.identifiers = {
            ("private_ble_device", self.PRIVATE_IRK),
            ("esphome", "strict-proxy"),
        }
        self.hass.config_entries = SimpleNamespace(
            async_entries=lambda domain: [
                SimpleNamespace(
                    entry_id="pble1",
                    domain="private_ble_device",
                    title="BLE Device Tracker",
                    data={"irk": self.PRIVATE_IRK},
                )
            ]
        )
        device_view = StrictRegistryView([strict_device])
        entity_view = StrictRegistryView([StrictEntity()])
        self.hass._device_registry = SimpleNamespace(
            devices=device_view,
            async_get=lambda device_id: strict_device
            if device_id == strict_device.id
            else None,
        )
        self.hass._entity_registry = SimpleNamespace(entities=entity_view)
        self.hass.states.set(
            "device_tracker.strict_watch",
            "home",
            {"current_address": "AA:BB:CC:DD:EE:10", "source": "SCAN-1"},
        )
        self.hub._invalidate_registry_caches()
        self.hub._refresh_private_ble_map(force=True)
        identity = self.hub._private_ble_identities[self.PRIVATE_KEY]
        self.assertEqual(identity["name"], "Strict Watch")
        self.assertEqual(identity["current_address"], "AABBCCDDEE10")
        self.assertEqual(
            self.hub._private_ble_address_map, {"AABBCCDDEE10": self.PRIVATE_KEY}
        )

        # Scanner mapping uses the same safe view iteration and config_entry_id.
        lookup = self.hub._scanner_lookup(force=True)
        self.assertEqual(lookup["config_entries"]["CE_STRICT"], "office")
        self.assertEqual(lookup["device_ids"]["STRICT_DEV"], "office")
        self.assertEqual(lookup["identifiers"]["STRICT-PROXY"], "office")
        self.assertEqual(lookup["mac"]["AABBCCDDEE77"], "office")
        self.assertEqual(
            self.hub._resolve_scanner_area("ce_strict", lookup), "office"
        )
        # Radar candidate detection also safely reads the entity view.
        self.assertIsInstance(self.hub.get_radar_candidates(), list)

        self.hub._private_ble_last_refresh_ts = 123.0
        self.hub._private_ble_last_ondemand_refresh_ts = 456.0
        self.hub._invalidate_registry_caches()
        self.assertIsNone(self.hub._private_ble_last_refresh_ts)
        self.assertIsNone(self.hub._private_ble_last_ondemand_refresh_ts)

    async def test_private_ble_registry_failure_preserves_identity_and_recovers(self):
        raw_a = "AA:BB:CC:DD:EE:10"
        raw_b = "AA:BB:CC:DD:EE:11"
        self._configure_private_ble(current_address=raw_a)
        self.hub._invalidate_registry_caches()
        discovery = self.hass.ble_discovery[0]
        discovery(
            SimpleNamespace(
                address=raw_a, name="Watch", rssi=-60, source="SCAN-1"
            ),
            None,
        )
        self.hass.ble_adv[raw_a](
            SimpleNamespace(
                address=raw_a, name="Watch", rssi=-59, source="SCAN-1"
            )
        )
        self.assertEqual(
            self.hub.ble.get_device(self.PRIVATE_KEY)["seen_count"], 2
        )
        self.assertIn(
            "AABBCCDDEE10",
            self.hub._private_ble_known_addresses[self.PRIVATE_KEY],
        )

        for which, mode in (
            ("er", "raise"),
            ("er", "none"),
            ("dr", "raise"),
            ("dr", "none"),
        ):
            module = self.hub_module.er if which == "er" else self.hub_module.dr
            if mode == "raise":
                patcher = mock.patch.object(
                    module,
                    "async_get",
                    side_effect=RuntimeError("registry temporarily unavailable"),
                )
            else:
                patcher = mock.patch.object(
                    module, "async_get", return_value=None
                )
            self.hub._invalidate_registry_caches()
            self.hub._ble_dirty = False
            with patcher:
                self.hub._refresh_private_ble_map(force=True)
            self.assertIsNotNone(self.hub.ble.get_device(self.PRIVATE_KEY))
            self.assertEqual(
                self.hub.ble.get_device(self.PRIVATE_KEY)["seen_count"], 2
            )
            identity = self.hub._private_ble_identities.get(self.PRIVATE_KEY)
            self.assertIsNotNone(identity)
            self.assertEqual(identity["name"], "Alice's Watch")
            self.assertEqual(
                self.hub._private_ble_address_map,
                {"AABBCCDDEE10": self.PRIVATE_KEY},
            )
            self.assertIn(
                "AABBCCDDEE10",
                self.hub._private_ble_known_addresses[self.PRIVATE_KEY],
            )
            self.assertFalse(self.hub._ble_dirty)

        # Recovery applies a rotated tracker address normally.
        self.hass.states.set(
            "device_tracker.alice_watch",
            "home",
            {"current_address": raw_b, "source": "SCAN-1"},
        )
        self.hub._invalidate_registry_caches()
        self.hub._refresh_private_ble_map(force=True)
        self.assertEqual(
            self.hub._private_ble_address_map, {"AABBCCDDEE11": self.PRIVATE_KEY}
        )
        self.assertEqual(
            self.hub.ble.get_device(self.PRIVATE_KEY)["current_address"],
            "AABBCCDDEE11",
        )

    async def test_private_ble_setup_refresh_runs_only_when_ble_api_available(self):
        raw_a = "AA:BB:CC:DD:EE:10"
        original_api = getattr(
            self.hub_module.bluetooth_component,
            "async_register_advertisement_callback",
        )
        try:
            self.hub_module.bluetooth_component.async_register_advertisement_callback = None
            self.hub._stop_bluetooth()
            with mock.patch.object(
                self.hub, "_refresh_private_ble_map"
            ) as refresh:
                self.hub._setup_bluetooth()
                refresh.assert_not_called()
            self.assertFalse(self.hub._ble_available)
            self.assertEqual(self.hub._private_ble_identities, {})
        finally:
            self.hub_module.bluetooth_component.async_register_advertisement_callback = original_api

        self._configure_private_ble(current_address=raw_a)
        self.hub._stop_bluetooth()
        self.hub._setup_bluetooth()
        self.assertTrue(self.hub._ble_available)
        self.assertIn(self.PRIVATE_KEY, self.hub._private_ble_identities)
        self.assertEqual(
            self.hub._private_ble_address_map, {"AABBCCDDEE10": self.PRIVATE_KEY}
        )

    async def test_private_ble_rename_broadcasts_state_evidence(self):
        raw_a = "AA:BB:CC:DD:EE:10"
        self._configure_private_ble(
            name_by_user="Old Watch", current_address=raw_a
        )
        self.hub._invalidate_registry_caches()
        self._set_valid_radar()
        await self.hub.async_save_rooms(ROOM_CONFIG)
        await self.hub.async_save_settings(
            {"scanner_area_overrides": {"SCAN-1": "office"}}
        )
        await self.hub.async_save_profiles(
            [
                {
                    "id": "alice",
                    "name": "Alice",
                    "color": "#112233",
                    "devices": [
                        {
                            "address": self.PRIVATE_KEY,
                            "name": "Old Watch",
                            "main": True,
                        }
                    ],
                }
            ]
        )
        discovery = self.hass.ble_discovery[0]
        discovery(
            SimpleNamespace(
                address=raw_a, name="Watch", rssi=-60, source="SCAN-1"
            ),
            None,
        )
        self.hass.ble_adv[raw_a](
            SimpleNamespace(
                address=raw_a, name="Watch", rssi=-59, source="SCAN-1"
            )
        )
        self.hub._refresh_all_sensors(time_module.time(), publish=False)
        self.hub._publish_state(time_module.time(), force=True)
        events: list[dict] = []
        unsub = self.hub.add_state_listener(events.append)
        try:
            await self.hub._async_tick()
            events.clear()
            self.hass._device_registry.devices["pble_dev"].name_by_user = (
                "New Watch"
            )
            self.hub._invalidate_registry_caches()
            self.hub._last_ble_publish_ts = 0.0
            await self.hub._async_tick()
            self.assertTrue(events)
            target = next(iter(events[-1]["global_targets"].values()))
            self.assertEqual(target["profile_id"], "alice")
            self.assertEqual(target["profile_name"], "Alice")
            evidence = target["profile_evidence"]
            self.assertIsNotNone(evidence)
            self.assertEqual(
                evidence["devices"][0]["device_name"], "New Watch"
            )
            self.assertEqual(
                evidence["devices"][0]["identity_type"], "private_ble_device"
            )
            self.assertEqual(
                evidence["devices"][0]["current_address"], "AABBCCDDEE10"
            )
        finally:
            unsub()

    async def test_radar_state_changed_immediate_and_no_tick_storm(self):
        current = [2000.0]
        with mock.patch.object(
            self.hub_module.time, "time", side_effect=lambda: current[0]
        ):
            self._set_valid_radar()
            await self.hub.async_save_rooms(ROOM_CONFIG)
            events = []
            self.hub.add_state_listener(events.append)

            for now in (2000.5, 2001.0, 2001.5):
                current[0] = now
                await self.hub._async_tick()
            self.assertEqual(events, [])
            state = self.hub.tracking.get_state()
            self.assertEqual(len(state["global_targets"]), 1)
            target = next(iter(state["global_targets"].values()))
            self.assertAlmostEqual(target["x"], 1300)
            target_id = target["id"]

            # Immediate state_changed path updates and broadcasts right away.
            self.hass.states.set("sensor.epp_office_target_1_x", "500")
            callbacks = [
                callback
                for key, callback in self.hass.state_listeners.items()
                if "sensor.epp_office_target_1_x" in key
            ]
            self.assertTrue(callbacks)
            callbacks[0](None)
            self.assertEqual(len(events), 1)
            moved = events[0]["global_targets"][target_id]
            self.assertAlmostEqual(moved["x"], 1500)

            # Further unchanged ticks do not rebroadcast.
            events.clear()
            for now in (2002.0, 2002.5):
                current[0] = now
                await self.hub._async_tick()
            self.assertEqual(events, [])
            self.assertEqual(
                list(self.hub.tracking.get_state()["global_targets"]),
                [target_id],
            )

    async def test_radar_status_rejects_unavailable_invalid_states(self):
        await self.hub.async_save_rooms(ROOM_CONFIG)
        status = self.hub.get_radar_status()[0]
        self.assertEqual(status["status"], "missing")
        self.assertFalse(status["complete"])
        self.assertEqual(status["present"], [])

        self._set_valid_radar()
        status = self.hub.get_radar_status()[0]
        self.assertEqual(status["status"], "ok")
        self.assertTrue(status["complete"])
        self.assertEqual(status["valid_targets"], [1])
        self.assertEqual(status["invalid_targets"], [])
        self.assertEqual(status["invalid_entities"], [])

        # y unavailable but distance fallback makes target valid -> not "ok".
        self.hass.states.set("sensor.epp_office_target_1_y", "unavailable")
        status = self.hub.get_radar_status()[0]
        self.assertEqual(status["status"], "partial")
        self.assertFalse(status["complete"])
        self.assertIn("sensor.epp_office_target_1_y", status["invalid_entities"])
        self.assertEqual(status["valid_targets"], [1])

        for suffix in ("x", "y", "distance"):
            self.hass.states.set(
                f"sensor.epp_office_target_1_{suffix}", "unknown"
            )
        status = self.hub.get_radar_status()[0]
        self.assertEqual(status["status"], "invalid")
        self.assertFalse(status["complete"])
        self.assertEqual(status["valid_targets"], [])
        self.assertEqual(status["invalid_targets"], [1])
        self.assertEqual(status["numeric_entities"], [])

        self._set_valid_radar(x="0", y="0", distance="0")
        status = self.hub.get_radar_status()[0]
        self.assertEqual(status["status"], "invalid")
        self.assertEqual(status["valid_targets"], [])

        for suffix in ("x", "y", "distance"):
            self.hass.states.remove(f"sensor.epp_office_target_1_{suffix}")
        status = self.hub.get_radar_status()[0]
        self.assertEqual(status["status"], "missing")
        self.assertEqual(len(status["missing"]), 3)

    async def test_scanner_registry_mapping_and_override_validation(self):
        devices = {
            "d1": SimpleNamespace(
                id="d1",
                area_id="office",
                connections={("mac", "AA:BB:CC:DD:EE:FF")},
                identifiers={("esphome", "proxy-1"), ("shared", "dup")},
                config_entries={"ce1"},
            ),
            "d2": SimpleNamespace(
                id="d2",
                area_id="hall",
                connections={("bluetooth", "11:22:33:44:55:66")},
                identifiers={("esphome", "proxy-2"), ("shared", "dup")},
                config_entries={"ce1", "ce2"},
            ),
            "d3": SimpleNamespace(
                id="d3",
                area_id="office",
                connections={("zigbee", "AA:BB:CC:DD:EE:00")},
                identifiers=set(),
                config_entries={"ce2"},
            ),
        }
        self.hass._device_registry = SimpleNamespace(
            devices=devices, async_get=lambda device_id: devices.get(device_id)
        )
        self.hub._invalidate_registry_caches()

        self.assertEqual(
            self.hub._resolve_scanner_area("aa:bb:cc:dd:ee:ff"), "office"
        )
        self.assertEqual(
            self.hub._resolve_scanner_area("11-22-33-44-55-66"), "hall"
        )
        self.assertEqual(self.hub._resolve_scanner_area("proxy-1"), "office")
        self.assertEqual(self.hub._resolve_scanner_area("proxy-2"), "hall")
        self.assertEqual(self.hub._resolve_scanner_area("D1"), "office")
        # Ambiguous identifiers/config entries and non-MAC connection types
        # must not resolve via last-wins.
        self.assertEqual(self.hub._resolve_scanner_area("dup"), "")
        self.assertEqual(self.hub._resolve_scanner_area("ce1"), "")
        self.assertEqual(self.hub._resolve_scanner_area("ce2"), "")
        self.assertEqual(
            self.hub._resolve_scanner_area("AA:BB:CC:DD:EE:00"), ""
        )

        before_settings = copy.deepcopy(self.hub.data["settings"])
        before_saves = len(self.hass._saved)
        with self.assertRaisesRegex(ValueError, "unknown HA Area"):
            await self.hub.async_save_settings(
                {"scanner_area_overrides": {"SCAN-1": "does-not-exist"}}
            )
        self.assertEqual(self.hub.data["settings"], before_settings)
        self.assertEqual(len(self.hass._saved), before_saves)

        saved = await self.hub.async_save_settings(
            {"scanner_area_overrides": {"SCAN-1": "office"}}
        )
        self.assertEqual(
            saved["scanner_area_overrides"], {"SCAN-1": "office"}
        )
        self.assertEqual(
            self.hass._stored["prism"]["settings"]["scanner_area_overrides"],
            {"SCAN-1": "office"},
        )

    async def test_scanner_mapping_uses_bluetooth_config_entries_and_cache(self):
        devices = {
            "ep_office": SimpleNamespace(
                id="ep_office",
                area_id="office",
                connections={("mac", "11:22:33:44:55:66")},
                identifiers={("esphome", "ep-office")},
                config_entry_id="esphome_office",
            ),
            "ep_hall": SimpleNamespace(
                id="ep_hall",
                area_id="hall",
                connections={("mac", "66:55:44:33:22:11")},
                identifiers={("esphome", "ep-hall")},
                config_entry_id="esphome_hall",
            ),
            "ambig_office": SimpleNamespace(
                id="ambig_office",
                area_id="office",
                connections=set(),
                identifiers=set(),
                config_entry_id="esphome_shared",
            ),
            "ambig_hall": SimpleNamespace(
                id="ambig_hall",
                area_id="hall",
                connections=set(),
                identifiers=set(),
                config_entry_id="esphome_shared",
            ),
            "no_area": SimpleNamespace(
                id="no_area",
                area_id=None,
                connections=set(),
                identifiers=set(),
                config_entry_id="esphome_no_area",
            ),
        }
        self.hass._device_registry = SimpleNamespace(
            devices=devices, async_get=lambda device_id: devices.get(device_id)
        )
        entries = [
            # Bluetooth proxy scanner MAC (AA:BB...) differs from the device's
            # Wi-Fi/network MAC (11:22...); source_device_id is authoritative.
            SimpleNamespace(
                entry_id="bt_office",
                domain="bluetooth",
                unique_id="AA:BB:CC:DD:EE:FF",
                data={
                    "source": "AA:BB:CC:DD:EE:FF",
                    "source_device_id": "ep_office",
                    "source_config_entry_id": "esphome_hall",
                    "source_domain": "esphome",
                    "source_model": "Everything Presence Pro",
                },
            ),
            # No source_device_id -> unambiguous source_config_entry_id.
            SimpleNamespace(
                entry_id="bt_fallback",
                domain="bluetooth",
                unique_id="proxy-fallback",
                data={
                    "source": "proxy-fallback",
                    "source_config_entry_id": "esphome_hall",
                },
            ),
            # source_device_id has no area and shared config entry is ambiguous.
            SimpleNamespace(
                entry_id="bt_ambiguous",
                domain="bluetooth",
                unique_id="proxy-ambiguous",
                data={
                    "source": "proxy-ambiguous",
                    "source_device_id": "no_area",
                    "source_config_entry_id": "esphome_shared",
                },
            ),
            # Missing metadata stays unmapped for explicit overrides.
            SimpleNamespace(
                entry_id="bt_missing",
                domain="bluetooth",
                unique_id="proxy-missing",
                data={
                    "source": "proxy-missing",
                    "source_device_id": "unknown-device",
                    "source_config_entry_id": "unknown-entry",
                },
            ),
        ]
        calls: list[str] = []

        def async_entries(domain):
            calls.append(domain)
            if domain == "bluetooth":
                return list(entries)
            return []

        self.hass.config_entries = SimpleNamespace(async_entries=async_entries)
        self.hub._invalidate_registry_caches()
        current = [20000.0]
        with mock.patch.object(
            self.hub_module.time, "time", side_effect=lambda: current[0]
        ):
            lookup = self.hub._scanner_lookup()
            self.assertEqual(calls.count("bluetooth"), 1)
            self.assertEqual(
                lookup["bluetooth_sources"]["AABBCCDDEEFF"], "office"
            )
            # Casing/separators normalize to the same scanner source.
            self.assertEqual(
                self.hub._resolve_scanner_area("aa-bb-cc-dd-ee-ff", lookup),
                "office",
            )
            self.assertEqual(
                self.hub._resolve_scanner_area("AA:BB:CC:DD:EE:FF", lookup),
                "office",
            )
            self.assertEqual(
                self.hub._resolve_scanner_area("PROXY-FALLBACK", lookup), "hall"
            )
            self.assertEqual(
                self.hub._resolve_scanner_area("proxy-ambiguous", lookup), ""
            )
            self.assertEqual(
                self.hub._resolve_scanner_area("proxy-missing", lookup), ""
            )
            # Cached within TTL (no repeated config-entry reads).
            self.assertEqual(
                self.hub._resolve_scanner_area("AA:BB:CC:DD:EE:FF"), "office"
            )
            self.assertEqual(calls.count("bluetooth"), 1)

            # New scanner entry appears; cached lookup stays stale until TTL.
            entries.append(
                SimpleNamespace(
                    entry_id="bt_new",
                    domain="bluetooth",
                    unique_id="NEW-PROXY",
                    data={
                        "source": "NEW-PROXY",
                        "source_config_entry_id": "esphome_hall",
                    },
                )
            )
            current[0] += self.hub_module._AREA_CACHE_TTL_SECONDS + 0.1
            lookup = self.hub._scanner_lookup()
            self.assertEqual(calls.count("bluetooth"), 2)
            self.assertEqual(
                self.hub._resolve_scanner_area("new-proxy", lookup), "hall"
            )
            self.hub._invalidate_registry_caches()
            self.assertIsNone(self.hub._scanner_lookup_cache)

        # Explicit settings override wins over auto-mapped Bluetooth source.
        await self.hub.async_save_settings(
            {"scanner_area_overrides": {"AA:BB:CC:DD:EE:FF": "hall"}}
        )
        self.assertEqual(
            self.hub._resolve_scanner_area("aa-bb-cc-dd-ee-ff"), "hall"
        )

        # Config-entry API failures/missing APIs are defensive.
        self.hass.config_entries = SimpleNamespace(
            async_entries=lambda domain: (_ for _ in ()).throw(
                RuntimeError("config entries unavailable")
            )
        )
        self.hub._invalidate_registry_caches()
        lookup = self.hub._scanner_lookup(force=True)
        self.assertEqual(lookup["bluetooth_sources"], {})
        self.assertEqual(
            self.hub._resolve_scanner_area("11-22-33-44-55-66", lookup), "office"
        )
        del self.hass.config_entries
        self.hub._invalidate_registry_caches()
        self.assertEqual(
            self.hub._resolve_scanner_area("11-22-33-44-55-66"), "office"
        )

    async def test_profile_continuity_memory_and_idempotent_build(self):
        from custom_components.prism.core.profiles import (
            PROFILE_CONTINUITY_GRACE_SECONDS,
        )

        address = "AA:BB:CC:DD:EE:71"
        current = [3000.0]
        with mock.patch.object(
            self.hub_module.time, "time", side_effect=lambda: current[0]
        ):
            self._set_valid_radar()
            await self.hub.async_save_rooms(ROOM_CONFIG)
            await self.hub.async_save_settings(
                {"scanner_area_overrides": {"SCAN-1": "office"}}
            )
            await self.hub.async_save_profiles(
                [
                    {
                        "id": "alice",
                        "name": "Alice",
                        "color": "#112233",
                        "devices": [
                            {"address": address, "name": "Phone", "main": True}
                        ],
                    }
                ]
            )
            discovery = self.hass.ble_discovery[0]
            discovery(
                SimpleNamespace(
                    address=address, name="Phone", rssi=-60, source="SCAN-1"
                ),
                None,
            )
            self.hass.ble_adv[address](
                SimpleNamespace(
                    address=address, name="Phone", rssi=-61, source="SCAN-1"
                )
            )
            self.hub._refresh_all_sensors(current[0], publish=False)
            state = self.hub.build_state_payload(current[0])
            target = next(iter(state["global_targets"].values()))
            self.assertEqual(target["profile_id"], "alice")
            target_id = target["id"]
            memory = self.hub._profile_memory
            self.assertEqual(memory["alice"]["target_id"], target_id)
            self.assertEqual(memory["alice"]["last_assigned_ts"], current[0])
            self.assertEqual(memory["alice"]["updated_ts"], current[0])
            self.assertEqual(memory["alice"]["in_room"], "office")

            # Same-timestamp repeated build (bootstrap + publish) is idempotent:
            # same labels/evidence/confidence and memory, no compounded bonus.
            state_repeat = self.hub.build_state_payload(current[0])
            target_repeat = state_repeat["global_targets"][target_id]
            self.assertEqual(target_repeat["profile_id"], "alice")
            self.assertEqual(
                target_repeat["profile_confidence"], target["profile_confidence"]
            )
            self.assertEqual(
                target_repeat["profile_evidence"], target["profile_evidence"]
            )
            self.assertLessEqual(target_repeat["profile_confidence"], 1.0)
            self.assertEqual(self.hub._profile_memory, memory)

            # Next timestamp applies continuity for the same target.
            current[0] = 3001.0
            later = self.hub.build_state_payload(current[0])
            later_target = later["global_targets"][target_id]
            self.assertEqual(later_target["profile_id"], "alice")
            continuity = later_target["profile_evidence"]["continuity"]
            self.assertIsNotNone(continuity)
            self.assertTrue(continuity["applied"])
            self.assertEqual(continuity["match"], "same_target")
            self.assertGreater(continuity["score_multiplier"], 1.0)
            self.assertLessEqual(later_target["profile_confidence"], 1.0)

            # Continuity debug/confidence churn is excluded from stable
            # broadcast signatures.
            sig_later = self.hub._stable_state_signature(later)
            current[0] = 3002.0
            later2 = self.hub.build_state_payload(current[0])
            self.assertEqual(
                self.hub._stable_state_signature(later2), sig_later
            )

            # Evidence disappearing removes the label (no resurrection) while
            # memory is kept briefly with the last successful timestamp.
            self.hub.ble.devices.clear()
            current[0] = 3002.5
            no_evidence = self.hub.build_state_payload(current[0])
            no_target = no_evidence["global_targets"][target_id]
            self.assertIsNone(no_target["profile_id"])
            self.assertIn("alice", self.hub._profile_memory)
            self.assertEqual(
                self.hub._profile_memory["alice"]["last_assigned_ts"], 3002.0
            )

            current[0] = 3002.0 + PROFILE_CONTINUITY_GRACE_SECONDS + 1.0
            expired = self.hub.build_state_payload(current[0])
            self.assertIsNone(expired["global_targets"][target_id]["profile_id"])
            self.assertEqual(self.hub._profile_memory, {})

    async def test_profile_deleted_prunes_memory_and_label(self):
        address = "AA:BB:CC:DD:EE:72"
        current = [4000.0]
        with mock.patch.object(
            self.hub_module.time, "time", side_effect=lambda: current[0]
        ):
            self._set_valid_radar()
            await self.hub.async_save_rooms(ROOM_CONFIG)
            await self.hub.async_save_settings(
                {"scanner_area_overrides": {"SCAN-1": "office"}}
            )
            profile = {
                "id": "alice",
                "name": "Alice",
                "color": "#112233",
                "devices": [{"address": address, "name": "Phone", "main": True}],
            }
            await self.hub.async_save_profiles([profile])
            self.hass.ble_discovery[0](
                SimpleNamespace(
                    address=address, name="Phone", rssi=-60, source="SCAN-1"
                ),
                None,
            )
            self.hass.ble_adv[address](
                SimpleNamespace(
                    address=address, name="Phone", rssi=-61, source="SCAN-1"
                )
            )
            self.hub._refresh_all_sensors(current[0], publish=False)
            state = self.hub.build_state_payload(current[0])
            target = next(iter(state["global_targets"].values()))
            self.assertEqual(target["profile_id"], "alice")
            self.assertIn("alice", self.hub._profile_memory)

            await self.hub.async_save_profiles([])
            self.assertEqual(self.hub._profile_memory, {})
            deleted = self.hub.build_state_payload(current[0] + 0.1)
            target = next(iter(deleted["global_targets"].values()))
            self.assertIsNone(target["profile_id"])
            self.assertIsNone(target["profile_name"])
            self.assertIsNone(target["profile_evidence"])

            # Hub stop resets in-memory continuity too.
            self.hub._profile_memory["alice"] = {
                "target_id": target["id"],
                "x": target["x"],
                "y": target["y"],
                "in_room": "office",
                "last_assigned_ts": current[0],
            }
            await self.hub.async_stop()
            self.assertEqual(self.hub._profile_memory, {})

    async def test_profile_device_change_prunes_memory_and_labels(self):
        address = "AA:BB:CC:DD:EE:73"
        other_address = "AA:BB:CC:DD:EE:74"
        current = [5000.0]
        with mock.patch.object(
            self.hub_module.time, "time", side_effect=lambda: current[0]
        ):
            self._set_valid_radar()
            await self.hub.async_save_rooms(ROOM_CONFIG)
            await self.hub.async_save_settings(
                {"scanner_area_overrides": {"SCAN-1": "office"}}
            )
            profile = {
                "id": "alice",
                "name": "Alice",
                "color": "#112233",
                "devices": [{"address": address, "name": "Phone", "main": True}],
            }
            await self.hub.async_save_profiles([profile])
            self.hass.ble_discovery[0](
                SimpleNamespace(
                    address=address, name="Phone", rssi=-60, source="SCAN-1"
                ),
                None,
            )
            self.hass.ble_adv[address](
                SimpleNamespace(
                    address=address, name="Phone", rssi=-61, source="SCAN-1"
                )
            )
            self.hub._refresh_all_sensors(current[0], publish=False)
            state = self.hub.build_state_payload(current[0])
            target = next(iter(state["global_targets"].values()))
            self.assertEqual(target["profile_id"], "alice")
            self.assertIn("alice", self.hub._profile_memory)

            # Same profile ID but changed device assignment (and main flag)
            # must clear continuity memory/label immediately.
            await self.hub.async_save_profiles(
                [
                    {
                        "id": "alice",
                        "name": "Alice",
                        "color": "#112233",
                        "devices": [
                            {
                                "address": other_address,
                                "name": "Other",
                                "main": True,
                            }
                        ],
                    }
                ]
            )
            self.assertEqual(self.hub._profile_memory, {})
            cleared = self.hub.build_state_payload(current[0] + 0.1)
            cleared_target = next(iter(cleared["global_targets"].values()))
            self.assertIsNone(cleared_target["profile_id"])
            self.assertIsNone(cleared_target["profile_evidence"])

            # Changing only main->secondary for the same address also clears.
            await self.hub.async_save_profiles(
                [
                    {
                        "id": "alice",
                        "name": "Alice",
                        "color": "#112233",
                        "devices": [
                            {"address": address, "name": "Phone", "main": True}
                        ],
                    }
                ]
            )
            current[0] = 5001.0
            self.hub.build_state_payload(current[0])
            self.assertIn("alice", self.hub._profile_memory)
            # Remove BLE evidence so the post-save publish cannot immediately
            # re-label; if save failed to prune memory it would be retained
            # within the grace window instead of becoming empty.
            self.hub.ble.devices.clear()
            await self.hub.async_save_profiles(
                [
                    {
                        "id": "alice",
                        "name": "Alice",
                        "color": "#112233",
                        "devices": [
                            {"address": address, "name": "Phone", "main": False}
                        ],
                    }
                ]
            )
            self.assertEqual(self.hub._profile_memory, {})

    async def test_restart_resets_profile_memory(self):
        self.hub._profile_memory["alice"] = {
            "target_id": "gt_1",
            "x": 0,
            "y": 0,
            "in_room": "office",
            "last_assigned_ts": 1.0,
        }
        await self.hub.async_stop()
        self.assertEqual(self.hub._profile_memory, {})
        self.assertEqual(self.hub._profile_memory_prior, {})
        self.hub._profile_memory["alice"] = {
            "target_id": "gt_1",
            "x": 0,
            "y": 0,
            "in_room": "office",
            "last_assigned_ts": 1.0,
        }
        await self.hub.async_start()
        self.assertEqual(self.hub._profile_memory, {})
        self.assertEqual(self.hub._profile_memory_prior, {})

    async def test_publish_state_signature_avoids_tick_storm_and_tracks_labels(self):
        address = "AA:BB:CC:DD:EE:75"
        current = [6000.0]
        events: list[dict] = []
        unsub = self.hub.add_state_listener(events.append)
        try:
            with mock.patch.object(
                self.hub_module.time, "time", side_effect=lambda: current[0]
            ):
                self._set_valid_radar()
                await self.hub.async_save_rooms(ROOM_CONFIG)
                await self.hub.async_save_settings(
                    {"scanner_area_overrides": {"SCAN-1": "office"}}
                )
                await self.hub.async_save_profiles(
                    [
                        {
                            "id": "alice",
                            "name": "Alice",
                            "color": "#112233",
                            "devices": [
                                {
                                    "address": address,
                                    "name": "Phone",
                                    "main": True,
                                }
                            ],
                        }
                    ]
                )
                self.hass.ble_discovery[0](
                    SimpleNamespace(
                        address=address, name="Phone", rssi=-60, source="SCAN-1"
                    ),
                    None,
                )
                self.hass.ble_adv[address](
                    SimpleNamespace(
                        address=address, name="Phone", rssi=-61, source="SCAN-1"
                    )
                )
                self.hub._refresh_all_sensors(current[0], publish=False)
                self.hub._publish_state(current[0], force=True)
                self.assertTrue(events)
                target_id = next(iter(events[-1]["global_targets"]))
                self.assertEqual(
                    events[-1]["global_targets"][target_id]["profile_id"],
                    "alice",
                )
                baseline_count = len(events)
                # Steady ticks update continuity memory/debug but must not
                # broadcast because the stable signature is unchanged.
                for step in range(1, 6):
                    current[0] = 6000.0 + step * 0.5
                    self.hub._refresh_all_sensors(current[0], publish=False)
                    self.hub._publish_state(current[0])
                self.assertEqual(len(events), baseline_count)

                # Label evidence disappearing is a real stable change.
                self.hub.ble.devices.clear()
                current[0] = 6003.0
                self.hub._refresh_all_sensors(current[0], publish=False)
                self.hub._publish_state(current[0])
                self.assertEqual(len(events), baseline_count + 1)
                last_target = events[-1]["global_targets"][target_id]
                self.assertIsNone(last_target["profile_id"])
                self.assertIsNone(last_target["profile_evidence"])
        finally:
            unsub()

    async def test_scanner_mapping_bt_entry_edge_cases_and_settings_cache(self):
        class StrictRegistryView:
            def __init__(self, values):
                self._values = list(values)

            def __iter__(self):
                return iter(self._values)

            @property
            def items(self):
                raise AssertionError("deprecated registry view.items accessed")

            @property
            def values(self):
                raise AssertionError("deprecated registry view.values accessed")

        class StrictDevice:
            def __init__(self, dev_id, area_id, entry_id):
                self.id = dev_id
                self.area_id = area_id
                self.connections = set()
                self.identifiers = set()
                self.config_entry_id = entry_id

            @property
            def config_entries(self):
                raise AssertionError("deprecated device.config_entries accessed")

        devices = StrictRegistryView(
            [
                StrictDevice("dev_office", "office", "esphome_office"),
                StrictDevice("dev_hall", "hall", "esphome_hall"),
            ]
        )
        self.hass._device_registry = SimpleNamespace(
            devices=devices,
            async_get=lambda device_id: next(
                (d for d in devices if d.id == device_id), None
            ),
        )
        entries = [
            # Invalid source_device_id falls back to unambiguous config entry.
            SimpleNamespace(
                entry_id="bt_fallback",
                unique_id="PROXY-FALLBACK",
                data={
                    "source": "PROXY-FALLBACK",
                    "source_device_id": "missing-device",
                    "source_config_entry_id": "esphome_hall",
                },
            ),
            # Non-MAC unique_id with source-only metadata.
            SimpleNamespace(
                entry_id="bt_source_only",
                unique_id=None,
                data={
                    "source": "SOURCE-ONLY",
                    "source_config_entry_id": "esphome_office",
                },
            ),
            # Duplicate scanner token across entries maps ambiguously.
            SimpleNamespace(
                entry_id="bt_collide_a",
                unique_id="COLLIDE",
                data={
                    "source_config_entry_id": "esphome_office",
                },
            ),
            SimpleNamespace(
                entry_id="bt_collide_b",
                unique_id="collide",
                data={
                    "source_config_entry_id": "esphome_hall",
                },
            ),
            # Malformed data shapes / missing keys are skipped.
            SimpleNamespace(entry_id="bt_no_data", unique_id="NO-DATA", data=None),
            SimpleNamespace(
                entry_id="bt_list_data", unique_id="LIST-DATA", data=["bad"]
            ),
            SimpleNamespace(
                entry_id="bt_empty_data", unique_id="EMPTY-DATA", data={}
            ),
        ]
        entry_calls: list[tuple[tuple, dict]] = []

        def keyword_only_entries(*args, **kwargs):
            entry_calls.append((args, kwargs))
            if args:
                raise TypeError("domain must be keyword")
            if kwargs.get("domain") != "bluetooth":
                return []
            return list(entries)

        self.hass.config_entries = SimpleNamespace(
            async_entries=keyword_only_entries
        )
        self.hub._invalidate_registry_caches()
        current = [21000.0]
        with mock.patch.object(
            self.hub_module.time, "time", side_effect=lambda: current[0]
        ):
            lookup = self.hub._scanner_lookup()
            self.assertTrue(
                any(
                    not args and kwargs.get("domain") == "bluetooth"
                    for args, kwargs in entry_calls
                )
            )
            self.assertEqual(
                lookup["bluetooth_source_names"]["PROXY-FALLBACK"], "hall"
            )
            self.assertEqual(
                lookup["bluetooth_source_names"]["SOURCE-ONLY"], "office"
            )
            self.assertIsNone(lookup["bluetooth_source_names"]["COLLIDE"])
            self.assertNotIn("NO-DATA", lookup["bluetooth_source_names"])
            self.assertNotIn("LIST-DATA", lookup["bluetooth_source_names"])
            self.assertNotIn("EMPTY-DATA", lookup["bluetooth_source_names"])
            self.assertEqual(lookup["bluetooth_sources"], {})
            self.assertEqual(
                self.hub._resolve_scanner_area("proxy-fallback", lookup), "hall"
            )
            self.assertEqual(
                self.hub._resolve_scanner_area("source-only", lookup), "office"
            )
            self.assertEqual(
                self.hub._resolve_scanner_area("collide", lookup), ""
            )
            self.assertEqual(self.hub._resolve_scanner_area("no-data", lookup), "")

            # A new BT entry appears without advancing the clock; saving
            # settings invalidates the cached lookup so it resolves immediately.
            entries.append(
                SimpleNamespace(
                    entry_id="bt_new",
                    unique_id="NEW-SCANNER",
                    data={"source_config_entry_id": "esphome_hall"},
                )
            )
            self.assertEqual(self.hub._resolve_scanner_area("NEW-SCANNER"), "")
            await self.hub.async_save_settings({})
            self.assertEqual(
                self.hub._resolve_scanner_area("NEW-SCANNER"), "hall"
            )

            # Override keys are MAC-normalized against separator/case variants.
            await self.hub.async_save_settings(
                {
                    "scanner_area_overrides": {
                        "aa-bb-cc-dd-ee-ff": "hall"
                    }
                }
            )
            self.assertEqual(
                self.hub._resolve_scanner_area("AA:BB:CC:DD:EE:FF"), "hall"
            )
            self.assertEqual(
                self.hub._resolve_scanner_area("aabbccddeeff"), "hall"
            )

    async def test_scanner_mac_normalization_strict_and_namespaces(self):
        devices = {
            "dev_mac": SimpleNamespace(
                id="dev_mac",
                area_id="hall",
                connections={("mac", "11:22:33:44:55:66")},
                identifiers=set(),
                config_entry_id=None,
            ),
            "dev_proxy": SimpleNamespace(
                id="dev_proxy",
                area_id="office",
                connections=set(),
                identifiers=set(),
                config_entry_id="esphome_proxy",
            ),
        }
        self.hass._device_registry = SimpleNamespace(
            devices=devices, async_get=lambda device_id: devices.get(device_id)
        )
        entries = [
            SimpleNamespace(
                entry_id="bt_proxy_name",
                unique_id="proxy-112233445566",
                data={
                    "source": "proxy-112233445566",
                    "source_config_entry_id": "esphome_proxy",
                },
            )
        ]
        self.hass.config_entries = SimpleNamespace(
            async_entries=lambda domain: list(entries)
            if domain == "bluetooth"
            else []
        )
        self.hub._invalidate_registry_caches()
        lookup = self.hub._scanner_lookup(force=True)
        # MAC token and non-MAC source name stay in separate namespaces.
        self.assertEqual(lookup["mac"]["112233445566"], "hall")
        self.assertEqual(
            lookup["bluetooth_source_names"]["PROXY-112233445566"], "office"
        )
        self.assertNotIn("PROXY-112233445566", lookup["bluetooth_sources"])
        self.assertNotIn("112233445566", lookup["bluetooth_sources"])
        self.assertEqual(
            self.hub._resolve_scanner_area("11:22:33:44:55:66", lookup), "hall"
        )
        self.assertEqual(
            self.hub._resolve_scanner_area("11-22-33-44-55-66", lookup), "hall"
        )
        self.assertEqual(
            self.hub._resolve_scanner_area("112233445566", lookup), "hall"
        )
        # The arbitrary source name containing 12 hex chars must not alias
        # the MAC-valued scanner mapping.
        self.assertEqual(
            self.hub._resolve_scanner_area("proxy-112233445566", lookup),
            "office",
        )

        # Overrides match MAC variants but a MAC override must not alias a
        # non-MAC source name that merely contains 12 hex characters.
        await self.hub.async_save_settings(
            {"scanner_area_overrides": {"112233445566": "hall"}}
        )
        self.assertEqual(
            self.hub._resolve_scanner_area("11:22:33:44:55:66"), "hall"
        )
        self.assertEqual(
            self.hub._resolve_scanner_area("proxy-112233445566"), "office"
        )

        # Strict MAC forms only.
        normalize = self.hub_module._normalize_mac
        for raw in (
            "112233445566",
            " 112233445566 ",
            "11:22:33:44:55:66",
            "aa-bb-cc-dd-ee-ff",
            "AA:BB:CC:DD:EE:FF",
        ):
            self.assertRegex(normalize(raw), r"^[0-9A-F]{12}$", msg=repr(raw))
        for raw in (
            None,
            123,
            "",
            "proxy-112233445566",
            "prefix112233445566",
            "112233445566suffix",
            "11:22-33:44:55:66",
            "11:22:33:44:55:66:77",
            "11 22 33 44 55 66",
            "11:22:33:44:55",
        ):
            self.assertEqual(normalize(raw), "", msg=repr(raw))

    async def test_scanner_mapping_skips_malformed_entry_properties(self):
        devices = {
            "dev_office": SimpleNamespace(
                id="dev_office",
                area_id="office",
                connections=set(),
                identifiers=set(),
                config_entry_id="esphome_office",
            )
        }
        self.hass._device_registry = SimpleNamespace(
            devices=devices, async_get=lambda device_id: devices.get(device_id)
        )

        class BadDataEntry:
            entry_id = "bt_bad_data"

            @property
            def data(self):
                raise RuntimeError("data exploded")

            unique_id = "BAD-DATA"

        class BadUniqueEntry:
            entry_id = "bt_bad_unique"
            data = {
                "source": "BAD-UNIQUE",
                "source_config_entry_id": "esphome_office",
            }

            @property
            def unique_id(self):
                raise RuntimeError("unique_id exploded")

        class BadIdEntry:
            @property
            def entry_id(self):
                raise RuntimeError("entry_id exploded")

            unique_id = "BAD-ID"
            data = {
                "source": "BAD-ID",
                "source_config_entry_id": "esphome_office",
            }

        class RaisingMapping(dict):
            def get(self, key, default=None):
                raise RuntimeError("mapping get exploded")

        entries = [
            BadDataEntry(),
            BadUniqueEntry(),
            BadIdEntry(),
            SimpleNamespace(
                entry_id="bt_bad_mapping",
                unique_id="BAD-MAPPING",
                data=RaisingMapping(
                    {"source_config_entry_id": "esphome_office"}
                ),
            ),
            SimpleNamespace(
                entry_id="bt_good",
                unique_id="GOOD-SCANNER",
                data={
                    "source": "GOOD-SCANNER",
                    "source_config_entry_id": "esphome_office",
                },
            ),
        ]
        self.hass.config_entries = SimpleNamespace(
            async_entries=lambda domain: list(entries)
            if domain == "bluetooth"
            else []
        )
        self.hub._invalidate_registry_caches()
        lookup = self.hub._scanner_lookup(force=True)
        self.assertEqual(
            lookup["bluetooth_source_names"].get("GOOD-SCANNER"), "office"
        )
        for bad in ("BAD-DATA", "BAD-UNIQUE", "BAD-ID", "BAD-MAPPING"):
            self.assertNotIn(bad, lookup["bluetooth_source_names"])
            self.assertEqual(self.hub._resolve_scanner_area(bad, lookup), "")

    async def test_scanner_mapping_bluetooth_entries_are_capped(self):
        cap = self.hub_module._BLUETOOTH_SCANNER_ENTRIES_CAP
        self.assertGreater(cap, 0)
        devices = [
            SimpleNamespace(
                id="ep_office",
                area_id="office",
                connections=set(),
                identifiers=set(),
                config_entry_id="esphome_office",
            )
        ]
        self.hass._device_registry = SimpleNamespace(
            devices=devices,
            async_get=lambda device_id: next(
                (d for d in devices if d.id == device_id), None
            ),
        )
        entries = [
            SimpleNamespace(
                entry_id=f"bt_{index:04d}",
                unique_id=f"SCAN-{index:04d}",
                data={
                    "source": f"SCAN-{index:04d}",
                    "source_config_entry_id": "esphome_office",
                },
            )
            for index in range(cap + 10)
        ]
        # Shuffled input must still deterministically retain the lowest
        # entry_ids rather than whichever entries an async_entries() view
        # happened to yield first.
        entries = entries[::-1]
        self.hass.config_entries = SimpleNamespace(
            async_entries=lambda domain: list(entries)
            if domain == "bluetooth"
            else []
        )
        self.hub._invalidate_registry_caches()
        current = [22000.0]
        with mock.patch.object(
            self.hub_module.time, "time", side_effect=lambda: current[0]
        ):
            bounded_entries = self.hub._bluetooth_scanner_entries()
            self.assertEqual(len(bounded_entries), cap)
            self.assertEqual(
                [entry.entry_id for entry in bounded_entries],
                [f"bt_{index:04d}" for index in range(cap)],
            )
            lookup = self.hub._scanner_lookup()
            sources = lookup["bluetooth_source_names"]
            self.assertIn("SCAN-0000", sources)
            self.assertIn(f"SCAN-{cap - 1:04d}", sources)
            self.assertNotIn(f"SCAN-{cap:04d}", sources)
            self.assertNotIn(f"SCAN-{cap + 9:04d}", sources)
            self.assertEqual(
                self.hub._resolve_scanner_area(
                    f"SCAN-{cap - 1:04d}", lookup
                ),
                "office",
            )
            self.assertEqual(
                self.hub._resolve_scanner_area(f"SCAN-{cap:04d}", lookup), ""
            )

    async def test_ws_save_requires_admin_and_validates(self):
        before_rooms = copy.deepcopy(self.hub.data["rooms"])
        before_profiles = copy.deepcopy(self.hub.data["profiles"])
        before_settings = copy.deepcopy(self.hub.data["settings"])

        non_admin = FakeConnection(admin=False)
        await self.ws_api.websocket_save_rooms(
            self.hass,
            non_admin,
            {"id": 1, "type": "prism/save_rooms", "rooms": ROOM_CONFIG},
        )
        await self.ws_api.websocket_save_profiles(
            self.hass,
            non_admin,
            {"id": 2, "type": "prism/save_profiles", "profiles": []},
        )
        await self.ws_api.websocket_save_settings(
            self.hass,
            non_admin,
            {"id": 3, "type": "prism/save_settings", "settings": {}},
        )
        for msg_id in (1, 2, 3):
            errors = [
                entry
                for entry in non_admin.sent
                if entry[0] == "error" and entry[1] == msg_id
            ]
            self.assertEqual(len(errors), 1)
            self.assertEqual(errors[0][2], "unauthorized")
        self.assertEqual(self.hub.data["rooms"], before_rooms)
        self.assertEqual(self.hub.data["profiles"], before_profiles)
        self.assertEqual(self.hub.data["settings"], before_settings)

        admin = FakeConnection(admin=True)
        await self.ws_api.websocket_save_rooms(
            self.hass,
            admin,
            {
                "id": 10,
                "type": "prism/save_rooms",
                "rooms": {
                    "bad": {
                        "name": "Bad",
                        "polygon": [{"x": 0, "y": 0}],
                        "sensors": [],
                    }
                },
            },
        )
        self.assertEqual(admin.sent[-1][0], "error")
        self.assertEqual(admin.sent[-1][2], "invalid_rooms")

        await self.ws_api.websocket_save_profiles(
            self.hass,
            admin,
            {
                "id": 11,
                "type": "prism/save_profiles",
                "profiles": [
                    {
                        "id": "pf_1",
                        "name": "Alice",
                        "color": "#112233",
                        "devices": [
                            {"address": "AA:BB:CC:DD:EE:01", "main": True},
                            {"address": "aa:bb:cc:dd:ee:01", "main": False},
                        ],
                    }
                ],
            },
        )
        self.assertEqual(admin.sent[-1][0], "error")
        self.assertEqual(admin.sent[-1][2], "invalid_profiles")
        self.assertIn("duplicate device", admin.sent[-1][3])

        await self.ws_api.websocket_save_settings(
            self.hass,
            admin,
            {
                "id": 12,
                "type": "prism/save_settings",
                "settings": {"ble_min_rssi": 100},
            },
        )
        self.assertEqual(admin.sent[-1][0], "error")
        self.assertEqual(admin.sent[-1][2], "invalid_settings")

        await self.ws_api.websocket_save_rooms(
            self.hass,
            admin,
            {"id": 13, "type": "prism/save_rooms", "rooms": ROOM_CONFIG},
        )
        self.assertEqual(admin.sent[-1][0], "result")
        self.assertEqual(admin.sent[-1][2]["rooms"]["office"]["name"], "Office")
        bootstrap = self.hub.build_bootstrap()
        self.assertGreater(bootstrap["config_revision"], 1)
        self.assertEqual(
            bootstrap["state"]["config_revision"],
            bootstrap["config_revision"],
        )

        # Other clients see the config revision change in the state broadcast.
        other = FakeConnection()
        await self.ws_api.websocket_subscribe_state(
            self.hass, other, {"id": 14, "type": "prism/subscribe_state"}
        )
        other.sent.clear()
        await self.hub.async_save_profiles([])
        state_events = [
            entry[2]
            for entry in other.sent
            if entry[0] == "event" and entry[1] == 14
        ]
        self.assertTrue(state_events)
        self.assertEqual(
            state_events[-1]["config_revision"], bootstrap["config_revision"] + 1
        )
        other.subscriptions[14]()

    async def test_save_persist_failure_rolls_back(self):
        self.hass._fail_save = True
        before_revision = self.hub._config_revision
        before_settings = copy.deepcopy(self.hub.data["settings"])
        before_ble_min = self.hub.ble.min_rssi
        before_saves = len(self.hass._saved)

        with self.assertRaises(RuntimeError):
            await self.hub.async_save_settings({"ble_min_rssi": -70})
        self.assertEqual(self.hub.data["settings"], before_settings)
        self.assertEqual(self.hub.ble.min_rssi, before_ble_min)
        self.assertEqual(self.hub._config_revision, before_revision)
        self.assertEqual(len(self.hass._saved), before_saves)

        with self.assertRaises(RuntimeError):
            await self.hub.async_save_rooms(ROOM_CONFIG)
        self.assertEqual(self.hub.data["rooms"], {})
        self.assertEqual(self.hub._radar_unsubs, {})
        self.assertEqual(self.hub._config_revision, before_revision)

        with self.assertRaises(RuntimeError):
            await self.hub.async_save_profiles(
                [
                    {
                        "id": "pf_1",
                        "name": "Alice",
                        "color": "#112233",
                        "devices": [],
                    }
                ]
            )
        self.assertEqual(self.hub.data["profiles"], [])
        self.assertEqual(self.hub._config_revision, before_revision)

        self.hass._fail_save = False
        await self.hub.async_save_settings({"ble_min_rssi": -70})
        self.assertEqual(self.hub.data["settings"]["ble_min_rssi"], -70)
        self.assertEqual(self.hub.ble.min_rssi, -70)
        self.assertEqual(
            self.hass._stored["prism"]["settings"]["ble_min_rssi"], -70
        )
        self.assertEqual(self.hub._config_revision, before_revision + 1)

    async def test_storage_load_reload_and_invalid_recovery(self):
        valid_hass = FakeHass()
        valid_hass._stored["prism"] = {
            "rooms": copy.deepcopy(ROOM_CONFIG),
            "profiles": [
                {
                    "id": "pf_persist",
                    "name": "Alice",
                    "color": "#112233",
                    "devices": [
                        {
                            "address": "AA:BB:CC:DD:EE:01",
                            "name": "Phone",
                            "main": True,
                        }
                    ],
                }
            ],
            "settings": {
                **self.hub_module.default_settings(),
                "ble_min_rssi": -82,
            },
        }
        hub1 = self.hub_module.PrismHub(valid_hass, "e1")
        valid_hass.data.setdefault("prism", {})["hub"] = hub1
        await hub1.async_start()
        self.assertEqual(hub1.data["rooms"]["office"]["name"], "Office")
        self.assertEqual(hub1.data["profiles"][0]["id"], "pf_persist")
        self.assertEqual(hub1.data["settings"]["ble_min_rssi"], -82)
        self.assertEqual(hub1.ble.min_rssi, -82)
        await hub1.async_save_settings({"ble_min_seen": 3})
        self.assertEqual(
            valid_hass._stored["prism"]["settings"]["ble_min_rssi"], -82
        )
        self.assertEqual(
            valid_hass._stored["prism"]["settings"]["ble_min_seen"], 3
        )
        saved_revision = hub1._config_revision
        await hub1.async_stop()
        valid_hass.data["prism"].pop("hub", None)

        hub2 = self.hub_module.PrismHub(valid_hass, "e1")
        valid_hass.data["prism"]["hub"] = hub2
        await hub2.async_start()
        self.assertEqual(hub2.data["rooms"]["office"]["name"], "Office")
        self.assertEqual(hub2.data["profiles"][0]["id"], "pf_persist")
        self.assertEqual(hub2.data["settings"]["ble_min_rssi"], -82)
        self.assertEqual(hub2.data["settings"]["ble_min_seen"], 3)
        self.assertEqual(hub2._config_revision, saved_revision)
        await hub2.async_stop()

        invalid_hass = FakeHass()
        invalid_hass._stored["prism"] = {
            "rooms": {
                "bad": {
                    "name": "Bad",
                    "polygon": [{"x": 0, "y": 0}],
                    "sensors": [],
                }
            },
            "profiles": [
                {
                    "id": "pf_1",
                    "name": "Alice",
                    "color": "#112233",
                    "devices": [
                        {"address": "AA:AA:AA:AA:AA:AA", "main": True}
                    ],
                },
                {
                    "id": "pf_2",
                    "name": "Bob",
                    "color": "#223344",
                    "devices": [
                        {"address": "aa:aa:aa:aa:aa:aa", "main": True}
                    ],
                },
            ],
            "settings": {"ble_min_rssi": 999, "unknown": True},
        }
        hub3 = self.hub_module.PrismHub(invalid_hass, "e1")
        invalid_hass.data.setdefault("prism", {})["hub"] = hub3
        await hub3.async_start()
        self.assertEqual(hub3.data["rooms"], {})
        self.assertEqual(hub3.data["profiles"], [])
        self.assertEqual(
            hub3.data["settings"], self.hub_module.default_settings()
        )
        self.assertEqual(hub3.ble.min_rssi, -90)
        await hub3.async_stop()


def _raise_registration_error():
    raise RuntimeError("registration failed")


if __name__ == "__main__":
    unittest.main()
