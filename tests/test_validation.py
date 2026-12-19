import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from custom_components.prism.core.radar import (  # noqa: E402
    build_sensor_observations,
    normalize_entity_prefix,
    radar_entity_ids,
)
from custom_components.prism.core.validation import (  # noqa: E402
    default_settings,
    normalize_settings,
    validate_profiles,
    validate_rooms,
)

ROOMS = {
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
                "target_count": 2,
            }
        ],
    }
}


class ValidationTests(unittest.TestCase):
    def test_default_settings(self):
        settings = default_settings()
        self.assertEqual(
            settings,
            {
                "mqtt_output_enabled": False,
                "mqtt_topic_prefix": "prism",
                "ble_min_rssi": -90,
                "ble_retention_seconds": 300,
                "ble_min_seen": 2,
                "scanner_area_overrides": {},
            },
        )
        # returned copy is mutable independently
        settings["mqtt_topic_prefix"] = "x"
        self.assertEqual(default_settings()["mqtt_topic_prefix"], "prism")

    def test_normalize_settings(self):
        settings = normalize_settings(
            {
                "mqtt_output_enabled": True,
                "mqtt_topic_prefix": " home/prism ",
                "ble_min_rssi": -85,
                "ble_retention_seconds": 600,
                "ble_min_seen": 3,
                "scanner_area_overrides": {"AA:BB": "office"},
            }
        )
        self.assertTrue(settings["mqtt_output_enabled"])
        self.assertEqual(settings["mqtt_topic_prefix"], "home/prism")
        self.assertEqual(settings["ble_min_rssi"], -85)
        self.assertEqual(settings["ble_retention_seconds"], 600)
        self.assertEqual(settings["ble_min_seen"], 3)
        self.assertEqual(settings["scanner_area_overrides"], {"AA:BB": "office"})

        merged = normalize_settings({"ble_min_seen": 5}, existing=settings)
        self.assertEqual(merged["ble_min_seen"], 5)
        self.assertEqual(merged["mqtt_topic_prefix"], "home/prism")

    def test_normalize_settings_rejects_bad_values(self):
        bad_values = [
            {"unknown": 1},
            {"mqtt_output_enabled": "yes"},
            {"mqtt_topic_prefix": ""},
            {"mqtt_topic_prefix": "bad/#"},
            {"ble_min_rssi": -200},
            {"ble_min_rssi": "strong"},
            {"ble_min_rssi": True},
            {"ble_retention_seconds": 5},
            {"ble_min_seen": 0},
            {"ble_min_seen": 1.5},
            {"scanner_area_overrides": []},
            {"scanner_area_overrides": {"AA": ""}},
        ]
        for raw in bad_values:
            with self.assertRaises(ValueError, msg=str(raw)):
                normalize_settings(raw)

    def test_validate_rooms_valid_and_normalizes(self):
        rooms = validate_rooms(
            {
                "office": {
                    "name": " Office ",
                    "polygon": [
                        {"x": 0, "y": 0},
                        {"x": 100, "y": 0},
                        {"x": 100, "y": 100},
                    ],
                    "sensors": [
                        {
                            "id": " radar_1 ",
                            "x": 50,
                            "y": 50,
                            "rotation_degrees": 90,
                            "entity_prefix": "sensor.EPP_Office",
                            "target_count": 2,
                        }
                    ],
                }
            }
        )
        self.assertEqual(rooms["office"]["name"], "Office")
        sensor = rooms["office"]["sensors"][0]
        self.assertEqual(sensor["id"], "radar_1")
        self.assertEqual(sensor["entity_prefix"], "epp_office")
        self.assertEqual(sensor["target_count"], 2)

    def test_validate_rooms_rejects_bad_config(self):
        base = {
            "name": "Office",
            "polygon": [
                {"x": 0, "y": 0},
                {"x": 100, "y": 0},
                {"x": 100, "y": 100},
            ],
            "sensors": [],
        }
        bad_rooms = [
            [],
            {"office": {**base, "polygon": base["polygon"][:2]}},
            {"office": {**base, "polygon": [{"x": 0, "y": 0}, {"x": "a", "y": 1}, {"x": 2, "y": 2}]}},
            {"office": {**base, "name": ""}},
            {"office": {**base, "polygon": [{"x": 0, "y": 0}, {"x": float("inf"), "y": 1}, {"x": 2, "y": 2}]}},
            {"office": base, " office ": base},
            {
                "office": {
                    **base,
                    "sensors": [
                        {"id": "", "x": 0, "y": 0, "entity_prefix": "a"}
                    ],
                }
            },
            {
                "office": {
                    **base,
                    "sensors": [
                        {"id": "s1", "x": 0, "y": 0, "entity_prefix": ""}
                    ],
                }
            },
            {
                "office": {
                    **base,
                    "sensors": [
                        {
                            "id": "s1",
                            "x": 0,
                            "y": 0,
                            "entity_prefix": "bad prefix",
                        }
                    ],
                }
            },
            {
                "office": {
                    **base,
                    "sensors": [
                        {
                            "id": "s1",
                            "x": 0,
                            "y": 0,
                            "entity_prefix": "ok",
                            "target_count": 4,
                        }
                    ],
                }
            },
            {
                "office": {
                    **base,
                    "sensors": [
                        {
                            "id": "s1",
                            "x": 0,
                            "y": 0,
                            "entity_prefix": "ok",
                            "target_count": 0,
                        }
                    ],
                }
            },
            {
                "office": {
                    **base,
                    "sensors": [
                        {"id": "s1", "x": 0, "y": 0, "entity_prefix": "ok"},
                        {"id": "s1", "x": 1, "y": 1, "entity_prefix": "ok2"},
                    ],
                }
            },
        ]
        for rooms in bad_rooms:
            with self.assertRaises(ValueError, msg=str(rooms)):
                validate_rooms(rooms)
        # Missing target_count defaults to 3.
        normalized = validate_rooms(
            {
                "office": {
                    "name": "Office",
                    "polygon": base["polygon"],
                    "sensors": [
                        {"id": "s1", "x": 0, "y": 0, "entity_prefix": "ok"}
                    ],
                }
            }
        )
        self.assertEqual(normalized["office"]["sensors"][0]["target_count"], 3)

    def test_validate_rooms_enforces_value_and_length_bounds(self):
        base = {
            "name": "Office",
            "polygon": [
                {"x": 0, "y": 0},
                {"x": 100, "y": 0},
                {"x": 100, "y": 100},
            ],
            "sensors": [],
        }
        cases = [
            {
                "office": {
                    **base,
                    "polygon": [
                        {"x": 1_000_001, "y": 0},
                        {"x": 100, "y": 0},
                        {"x": 100, "y": 100},
                    ],
                }
            },
            {"office": {**base, "polygon": [{"x": 0, "y": 0}, {"x": 1, "y": 0}, {"x": 1, "y": -1_000_001}]}},
            {"office": {**base, "name": "r" * 201}},
            {"office": {**base, "sensors": [{"id": "s", "x": 1_000_001, "y": 0, "entity_prefix": "ok"}]}},
            {"office": {**base, "sensors": [{"id": "s", "x": 0, "y": 0, "rotation_degrees": 3601, "entity_prefix": "ok"}]}},
            {"office": {**base, "sensors": [{"id": "s" * 101, "x": 0, "y": 0, "entity_prefix": "ok"}]}},
            {"office": {**base, "sensors": [{"id": "s", "x": 0, "y": 0, "entity_prefix": "p" * 151}]}},
        ]
        for rooms in cases:
            with self.assertRaises(ValueError, msg=str(rooms)):
                validate_rooms(rooms)

        # Boundary values are accepted.
        ok = validate_rooms(
            {
                "office": {
                    **base,
                    "polygon": [
                        {"x": -1_000_000, "y": -1_000_000},
                        {"x": 1_000_000, "y": 0},
                        {"x": 0, "y": 1_000_000},
                    ],
                    "sensors": [
                        {
                            "id": "s",
                            "x": -1_000_000,
                            "y": 1_000_000,
                            "rotation_degrees": -3600,
                            "entity_prefix": "ok",
                        }
                    ],
                }
            }
        )
        self.assertEqual(ok["office"]["sensors"][0]["rotation_degrees"], -3600.0)

    def test_validate_profiles_enforces_length_bounds(self):
        base_profile = {
            "id": "pf_1",
            "name": "Alice",
            "color": "#ff0000",
            "devices": [],
        }
        bad_profiles = [
            [{**base_profile, "id": "p" * 101}],
            [{**base_profile, "name": "n" * 101}],
            [
                {
                    **base_profile,
                    "devices": [
                        {
                            "address": "AA:BB:CC:DD:EE:01",
                            "name": "n" * 201,
                            "main": True,
                        }
                    ],
                }
            ],
            [
                {
                    **base_profile,
                    "devices": [
                        {
                            "address": "A" * 65,
                            "name": "Phone",
                            "main": True,
                        }
                    ],
                }
            ],
        ]
        for profiles in bad_profiles:
            with self.assertRaises(ValueError, msg=str(profiles)):
                validate_profiles(profiles)

    def test_normalize_settings_enforces_override_bounds(self):
        with self.assertRaises(ValueError):
            normalize_settings(
                {"scanner_area_overrides": {"a" * 256: "office"}}
            )
        with self.assertRaises(ValueError):
            normalize_settings(
                {"scanner_area_overrides": {"AA:BB": "o" * 101}}
            )
        with self.assertRaises(ValueError):
            normalize_settings({"mqtt_topic_prefix": "p" * 201})

    def test_validate_profiles(self):
        profiles = validate_profiles(
            [
                {
                    "id": "pf_1",
                    "name": " Alice ",
                    "color": "#FF0000",
                    "devices": [
                        {"address": "aa:bb:cc:dd:ee:01", "name": "Phone", "main": True},
                        {"address": "AA:BB:CC:DD:EE:02", "name": "Watch", "main": True},
                    ],
                }
            ]
        )
        self.assertEqual(profiles[0]["color"], "#ff0000")
        self.assertEqual(profiles[0]["devices"][0]["address"], "AA:BB:CC:DD:EE:01")
        self.assertTrue(profiles[0]["devices"][0]["main"])
        self.assertFalse(profiles[0]["devices"][1]["main"])

    def test_validate_profiles_rejects_invalid(self):
        base_profile = {
            "id": "pf_1",
            "name": "Alice",
            "color": "#ff0000",
            "devices": [],
        }
        bad = [
            "not-a-list",
            [{**base_profile, "id": ""}],
            [{**base_profile, "id": "pf_1"}, {**base_profile, "name": "Bob"}],
            [{**base_profile, "color": "red"}],
            [{**base_profile, "name": ""}],
            [
                {
                    **base_profile,
                    "devices": [
                        {"address": "AA:BB:CC:DD:EE:01", "main": True}
                    ],
                },
                {
                    "id": "pf_2",
                    "name": "Bob",
                    "color": "#00ff00",
                    "devices": [
                        {"address": "aa:bb:cc:dd:ee:01", "main": True}
                    ],
                },
            ],
            [
                {
                    **base_profile,
                    "devices": [{"address": "", "main": False}],
                }
            ],
        ]
        for profiles in bad:
            with self.assertRaises(ValueError, msg=str(profiles)):
                validate_profiles(profiles)

        with self.assertRaisesRegex(ValueError, "duplicate device"):
            validate_profiles(
                [
                    {
                        **base_profile,
                        "devices": [
                            {"address": "AA:BB:CC:DD:EE:01", "main": True},
                            {"address": "aa:bb:cc:dd:ee:01", "main": False},
                        ],
                    }
                ]
            )


class RadarTests(unittest.TestCase):
    def test_normalize_prefix_and_entity_ids(self):
        self.assertEqual(normalize_entity_prefix(" sensor.EPP_Office "), "epp_office")
        ids = radar_entity_ids("epp_office", 2)
        self.assertEqual(
            ids,
            [
                "sensor.epp_office_target_1_x",
                "sensor.epp_office_target_1_y",
                "sensor.epp_office_target_1_distance",
                "sensor.epp_office_target_2_x",
                "sensor.epp_office_target_2_y",
                "sensor.epp_office_target_2_distance",
            ],
        )

    def test_radar_entity_ids_handles_malformed_target_count(self):
        ids_bad = radar_entity_ids("p", "not-a-number")
        self.assertEqual(len(ids_bad), 9)
        self.assertEqual(radar_entity_ids("p", None), radar_entity_ids("p", 3))
        self.assertEqual(len(radar_entity_ids("p", 0)), 3)
        self.assertEqual(len(radar_entity_ids("p", 99)), 9)
        self.assertEqual(len(radar_entity_ids("p", -5)), 3)
        self.assertEqual(radar_entity_ids("", 3), [])

    def test_validate_rooms_rejects_duplicate_after_trim(self):
        base = {
            "name": "Office",
            "polygon": [
                {"x": 0, "y": 0},
                {"x": 100, "y": 0},
                {"x": 100, "y": 100},
            ],
            "sensors": [],
        }
        with self.assertRaisesRegex(ValueError, "duplicate room id"):
            validate_rooms({"office": base, " office ": base})

    def test_build_sensor_observations_from_states(self):
        states = {
            "sensor.epp_office_target_1_x": "200",
            "sensor.epp_office_target_1_y": "unavailable",
            "sensor.epp_office_target_1_distance": "800",
            "sensor.epp_office_target_2_x": "unknown",
            "sensor.epp_office_target_2_y": "unknown",
            "sensor.epp_office_target_2_distance": "unknown",
        }
        observations = build_sensor_observations(
            ROOMS,
            "office",
            ROOMS["office"]["sensors"][0],
            states.get,
            now_timestamp=100.0,
        )
        self.assertEqual(len(observations), 2)
        self.assertTrue(observations[0]["valid"])
        self.assertEqual(observations[0]["raw_y"], 800.0)
        self.assertAlmostEqual(observations[0]["x"], 1200.0)
        self.assertFalse(observations[1]["valid"])


if __name__ == "__main__":
    unittest.main()
