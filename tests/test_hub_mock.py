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

    def set(self, entity_id: str, value) -> None:
        self._states[entity_id] = SimpleNamespace(state=str(value))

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
