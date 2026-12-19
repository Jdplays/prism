import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from custom_components.prism.core.ghost import (  # noqa: E402
    filter_ghost_observations,
    is_ghost_observation,
)
from custom_components.prism.core.transform import (  # noqa: E402
    is_valid_target_values,
    parse_ha_float,
    parse_target_xy,
    transform_target_to_observation,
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
        "sensors": [],
    }
}


def raw_observation(obs_id, raw_x, raw_y):
    return {
        "id": obs_id,
        "x": 0.0,
        "y": 0.0,
        "raw_x": raw_x,
        "raw_y": raw_y,
        "source_room": "office",
        "source_sensor": "sensor",
        "source_target_id": 1,
        "in_room": "office",
        "valid": True,
        "last_seen": "2026-12-19T12:00:00Z",
    }


class TransformTests(unittest.TestCase):
    def test_parse_ha_float(self):
        self.assertEqual(parse_ha_float(" 12.5 "), 12.5)
        self.assertEqual(parse_ha_float(-3), -3.0)
        for value in (
            "",
            "  ",
            "unknown",
            "unavailable",
            "None",
            "NULL",
            None,
            "nan",
            "inf",
            "-inf",
            "abc",
            True,
        ):
            self.assertIsNone(parse_ha_float(value), value)

    def test_transform_uses_y_then_distance_fallback(self):
        sensor = {
            "id": "s1",
            "x": 1000,
            "y": 2000,
            "rotation_degrees": 0,
        }
        obs = transform_target_to_observation(
            ROOMS, "office", sensor, 1, "300", "400", "999", now_timestamp=100.0
        )
        self.assertTrue(obs["valid"])
        self.assertEqual(obs["id"], "office:s1:1")
        self.assertEqual(obs["raw_x"], 300.0)
        self.assertEqual(obs["raw_y"], 400.0)
        self.assertAlmostEqual(obs["x"], 1300.0)
        self.assertAlmostEqual(obs["y"], 2400.0)
        self.assertEqual(obs["in_room"], "office")

        fallback = transform_target_to_observation(
            ROOMS,
            "office",
            sensor,
            2,
            "300",
            "unavailable",
            "500",
            now_timestamp=100.0,
        )
        self.assertTrue(fallback["valid"])
        self.assertEqual(fallback["raw_y"], 500.0)
        self.assertAlmostEqual(fallback["y"], 2500.0)

        with_distance_only = transform_target_to_observation(
            ROOMS,
            "office",
            sensor,
            3,
            "300",
            None,
            "600",
            now_timestamp=100.0,
        )
        self.assertTrue(with_distance_only["valid"])
        self.assertEqual(with_distance_only["raw_y"], 600.0)

    def test_transform_rejects_invalid_and_zero_targets(self):
        sensor = {"id": "s1", "x": 0, "y": 0, "rotation_degrees": 0}
        invalid_x = transform_target_to_observation(
            ROOMS, "office", sensor, 1, "unknown", "100", "100"
        )
        self.assertFalse(invalid_x["valid"])
        self.assertEqual(invalid_x["in_room"], "")

        invalid_y = transform_target_to_observation(
            ROOMS, "office", sensor, 1, "100", "none", "null"
        )
        self.assertFalse(invalid_y["valid"])

        zero = transform_target_to_observation(
            ROOMS, "office", sensor, 1, "0", "0", "0"
        )
        self.assertFalse(zero["valid"])

    def test_parse_target_xy_validation_helper(self):
        self.assertEqual(parse_target_xy("300", "400", "999"), (300.0, 400.0))
        self.assertEqual(parse_target_xy("300", "unavailable", "500"), (300.0, 500.0))
        self.assertIsNone(parse_target_xy("unknown", "500", "500"))
        self.assertIsNone(parse_target_xy("0", "0", "0"))
        self.assertIsNone(parse_target_xy("1", "", ""))
        self.assertTrue(is_valid_target_values("300", "none", "500"))
        self.assertFalse(is_valid_target_values("unavailable", "500", "500"))
        self.assertFalse(is_valid_target_values("0", "0", "0"))

    def test_transform_outside_room(self):
        sensor = {"id": "s1", "x": 0, "y": 0, "rotation_degrees": 0}
        obs = transform_target_to_observation(
            ROOMS, "office", sensor, 1, "100", "9000", "9000"
        )
        self.assertTrue(obs["valid"])
        self.assertEqual(obs["in_room"], "")

    def test_transform_rotation(self):
        sensor = {"id": "s1", "x": 100, "y": 200, "rotation_degrees": 90}
        obs = transform_target_to_observation(
            ROOMS, "office", sensor, 1, "0", "500", "500"
        )
        self.assertAlmostEqual(obs["x"], 600.0)
        self.assertAlmostEqual(obs["y"], 200.0)


class GhostTests(unittest.TestCase):
    def test_ghost_at_double_range_same_bearing_is_filtered(self):
        near = raw_observation("office:epp_02:1", 450, 2000)
        far = raw_observation("office:epp_02:2", 450, 3900)
        filtered = filter_ghost_observations([near, far])
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0]["id"], near["id"])

    def test_distinct_targets_are_kept(self):
        first = raw_observation("office:epp_02:1", 450, 2000)
        second = raw_observation("office:epp_02:2", 1500, 2200)
        filtered = filter_ghost_observations([first, second])
        self.assertEqual(len(filtered), 2)

    def test_double_range_at_different_bearing_is_kept(self):
        near = raw_observation("office:epp_02:1", 1200, 1000)
        far = raw_observation("office:epp_02:2", 500, 3000)
        filtered = filter_ghost_observations([near, far])
        self.assertEqual(len(filtered), 2)

    def test_ratio_and_bearing_boundaries(self):
        near = raw_observation("near", 0, 1000)
        # 1.5x ratio is below 1.6 -> keep
        self.assertFalse(
            is_ghost_observation(
                raw_observation("far", 0, 1500), [near]
            )
        )
        # 2.5x ratio is above 2.4 -> keep
        self.assertFalse(
            is_ghost_observation(
                raw_observation("far", 0, 2500), [near]
            )
        )
        # 2x range, 12 degrees off -> ghost
        angle = math.radians(12)
        ghost = raw_observation(
            "far", 2000 * math.sin(angle), 2000 * math.cos(angle)
        )
        self.assertTrue(is_ghost_observation(ghost, [near]))
        # 2x range, 15 degrees off -> keep
        angle = math.radians(15)
        not_ghost = raw_observation(
            "far", 2000 * math.sin(angle), 2000 * math.cos(angle)
        )
        self.assertFalse(is_ghost_observation(not_ghost, [near]))

    def test_invalid_observations_are_passed_through(self):
        invalid = raw_observation("bad", 0, 0)
        invalid["valid"] = False
        self.assertEqual(len(filter_ghost_observations([invalid])), 1)


if __name__ == "__main__":
    unittest.main()
