import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from custom_components.prism.core.geometry import (  # noqa: E402
    find_containing_room,
    point_distance,
    point_in_polygon,
    sensor_local_to_global,
)


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.square = [
            {"x": 0, "y": 0},
            {"x": 100, "y": 0},
            {"x": 100, "y": 100},
            {"x": 0, "y": 100},
        ]

    def test_point_in_polygon(self):
        self.assertTrue(point_in_polygon({"x": 50, "y": 50}, self.square))
        self.assertFalse(point_in_polygon({"x": 150, "y": 50}, self.square))
        self.assertFalse(point_in_polygon({"x": 50, "y": 50}, self.square[:2]))
        self.assertFalse(point_in_polygon({"x": 5, "y": 5}, []))

    def test_sensor_local_to_global_rotation_zero(self):
        self.assertEqual(
            sensor_local_to_global(10, 20, 0, 100, 200),
            (110.0, 220.0),
        )

    def test_sensor_local_to_global_rotation_ninety(self):
        x, y = sensor_local_to_global(1000, 2000, 90, 100, 200)
        self.assertAlmostEqual(x, 1200.0)
        self.assertAlmostEqual(y, 1900.0)

    def test_sensor_local_to_global_rotation_ninety_local_y_forward(self):
        x, y = sensor_local_to_global(0, 0, 90, 0, 500)
        self.assertAlmostEqual(x, 500.0)
        self.assertAlmostEqual(y, 0.0)

    def test_find_containing_room_deterministic_overlap(self):
        rooms = {
            "room_b": {"polygon": self.square},
            "room_a": {"polygon": self.square},
        }
        self.assertEqual(
            find_containing_room(rooms, {"x": 50, "y": 50}), "room_a"
        )
        self.assertEqual(find_containing_room(rooms, {"x": 500, "y": 500}), "")

    def test_point_distance(self):
        self.assertAlmostEqual(point_distance(0, 0, 3, 4), 5.0)


if __name__ == "__main__":
    unittest.main()
