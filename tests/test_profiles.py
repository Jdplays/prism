import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from custom_components.prism.core.profiles import (  # noqa: E402
    PROFILE_EVIDENCE_WINDOW_SECONDS,
    estimate_ble_distance_mm,
    label_targets,
)
from custom_components.prism.core.timeutil import now_iso  # noqa: E402

NOW = 10000.0

ROOMS = {
    "office": {
        "name": "Office",
        "polygon": [
            {"x": 0, "y": 0},
            {"x": 3000, "y": 0},
            {"x": 3000, "y": 3000},
            {"x": 0, "y": 3000},
        ],
        "sensors": [
            {"id": "s1", "x": 0, "y": 0, "rotation_degrees": 0},
            {"id": "s2", "x": 0, "y": 0, "rotation_degrees": 0},
        ],
    }
}


def make_target(target_id, x=1000, y=1000, in_room="office"):
    return {
        "id": target_id,
        "x": x,
        "y": y,
        "in_room": in_room,
        "last_seen": now_iso(NOW),
        "observation_ids": [f"{in_room}:s1:1"],
        "confidence": 0.5,
    }


def make_device(address, name, area_id="office", rssi=-60, age=1.0, source="scanner-1"):
    return {
        "address": address,
        "name": name,
        "rssi": rssi,
        "best_rssi": rssi,
        "seen_count": 5,
        "first_seen": now_iso(NOW - 100),
        "last_seen": now_iso(NOW - age),
        "scanners": {
            source: {
                "rssi": rssi,
                "best_rssi": rssi,
                "seen_count": 5,
                "first_seen": now_iso(NOW - 100),
                "last_seen": now_iso(NOW - age),
                "area_id": area_id,
                "area_name": "Office" if area_id == "office" else None,
            }
        },
    }


def make_profile(profile_id, name, color, devices):
    return {
        "id": profile_id,
        "name": name,
        "color": color,
        "devices": devices,
    }


class ProfileMatchingTests(unittest.TestCase):
    def test_unlabelled_targets_have_null_label_fields(self):
        targets = {"gt_aaaa11112222": make_target("gt_aaaa11112222")}
        result = label_targets(targets, [], ROOMS, [], NOW)
        target = result["gt_aaaa11112222"]
        self.assertIsNone(target["profile_id"])
        self.assertIsNone(target["profile_name"])
        self.assertIsNone(target["profile_color"])
        self.assertEqual(target["profile_confidence"], 0.0)
        self.assertIsNone(target["profile_evidence"])

    def test_main_device_labels_target_with_evidence(self):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-55, age=2.0)
        profile = make_profile(
            "pf_1",
            "Alice",
            "#ff0000",
            [{"address": "AA:BB:CC:DD:EE:01", "name": "Phone", "main": True}],
        )
        targets = {"gt_111122223333": make_target("gt_111122223333")}
        result = label_targets(targets, [device], ROOMS, [profile], NOW)
        target = result["gt_111122223333"]
        self.assertEqual(target["profile_id"], "pf_1")
        self.assertEqual(target["profile_name"], "Alice")
        self.assertEqual(target["profile_color"], "#ff0000")
        self.assertGreater(target["profile_confidence"], 0.3)
        evidence = target["profile_evidence"]
        self.assertEqual(evidence["devices"][0]["address"], "AA:BB:CC:DD:EE:01")
        self.assertTrue(evidence["devices"][0]["main"])
        self.assertEqual(evidence["devices"][0]["area_id"], "office")
        self.assertIn("identity_type", evidence["devices"][0])
        self.assertIn("current_address", evidence["devices"][0])
        self.assertIsNone(evidence["devices"][0]["identity_type"])

    def test_private_ble_evidence_includes_identity_metadata(self):
        canonical = "PRIVATE_BLE:00112233445566778899AABBCCDDEEFF"
        device = make_device(canonical, "Alice Watch", rssi=-55, age=2.0)
        device["identity_type"] = "private_ble_device"
        device["current_address"] = "AABBCCDDEE10"
        profile = make_profile(
            "pf_1",
            "Alice",
            "#ff0000",
            [{"address": canonical, "name": "Alice Watch", "main": True}],
        )
        targets = {"gt_111122223333": make_target("gt_111122223333")}
        result = label_targets(targets, [device], ROOMS, [profile], NOW)
        evidence = result["gt_111122223333"]["profile_evidence"]
        self.assertIsNotNone(evidence)
        evidence_device = evidence["devices"][0]
        self.assertEqual(evidence_device["address"], canonical)
        self.assertEqual(evidence_device["device_name"], "Alice Watch")
        self.assertEqual(evidence_device["identity_type"], "private_ble_device")
        self.assertEqual(evidence_device["current_address"], "AABBCCDDEE10")

    def test_main_device_beats_secondary_for_same_profile(self):
        main_device = make_device("AA:BB:CC:DD:EE:01", "Main", rssi=-70, age=5.0)
        secondary_device = make_device(
            "AA:BB:CC:DD:EE:02", "Watch", rssi=-70, age=5.0
        )
        profile = make_profile(
            "pf_1",
            "Alice",
            "#00ff00",
            [
                {"address": "AA:BB:CC:DD:EE:01", "name": "Main", "main": True},
                {"address": "AA:BB:CC:DD:EE:02", "name": "Watch", "main": False},
            ],
        )
        targets = {"gt_1": make_target("gt_1")}
        result = label_targets(
            targets, [secondary_device, main_device], ROOMS, [profile], NOW
        )
        evidence = result["gt_1"]["profile_evidence"]["devices"]
        self.assertEqual(evidence[0]["address"], "AA:BB:CC:DD:EE:01")
        self.assertGreater(evidence[0]["score"], evidence[1]["score"])

        only_secondary = label_targets(
            targets, [secondary_device], ROOMS, [profile], NOW
        )["gt_1"]
        only_main = label_targets(
            targets, [main_device], ROOMS, [profile], NOW
        )["gt_1"]
        self.assertGreater(
            only_main["profile_confidence"], only_secondary["profile_confidence"]
        )

    def test_evidence_requires_recent_sighting_in_target_room(self):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", area_id="kitchen")
        profile = make_profile(
            "pf_1",
            "Alice",
            "#ff0000",
            [{"address": "AA:BB:CC:DD:EE:01", "main": True}],
        )
        targets = {"gt_1": make_target("gt_1", in_room="office")}
        result = label_targets(targets, [device], ROOMS, [profile], NOW)
        self.assertIsNone(result["gt_1"]["profile_id"])

        old_device = make_device(
            "AA:BB:CC:DD:EE:01",
            "Phone",
            area_id="office",
            age=PROFILE_EVIDENCE_WINDOW_SECONDS + 1,
        )
        result = label_targets(targets, [old_device], ROOMS, [profile], NOW)
        self.assertIsNone(result["gt_1"]["profile_id"])

        outside_target = {"gt_2": make_target("gt_2", in_room="")}
        result = label_targets(outside_target, [device], ROOMS, [profile], NOW)
        self.assertIsNone(result["gt_2"]["profile_id"])

    def test_recent_sighting_beats_old_sighting(self):
        profile = make_profile(
            "pf_1",
            "Alice",
            "#ff0000",
            [{"address": "AA:BB:CC:DD:EE:01", "main": True}],
        )
        targets = {"gt_1": make_target("gt_1")}
        recent = make_device("AA:BB:CC:DD:EE:01", "Phone", age=0.5)
        old = make_device("AA:BB:CC:DD:EE:01", "Phone", age=13.0)
        recent_conf = label_targets(
            targets, [recent], ROOMS, [profile], NOW
        )["gt_1"]["profile_confidence"]
        old_conf = label_targets(
            targets, [old], ROOMS, [profile], NOW
        )["gt_1"]["profile_confidence"]
        self.assertGreater(recent_conf, old_conf)

    def test_weaker_rssi_reduces_confidence(self):
        profile = make_profile(
            "pf_1",
            "Alice",
            "#ff0000",
            [{"address": "AA:BB:CC:DD:EE:01", "main": True}],
        )
        targets = {"gt_1": make_target("gt_1")}
        strong = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-50)
        weak = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-90)
        strong_conf = label_targets(
            targets, [strong], ROOMS, [profile], NOW
        )["gt_1"]["profile_confidence"]
        weak_conf = label_targets(
            targets, [weak], ROOMS, [profile], NOW
        )["gt_1"]["profile_confidence"]
        self.assertGreater(strong_conf, weak_conf)
        # -90 dBm is weak enough to fall below the conservative threshold or
        # at least be much lower; it should not be labelled strongly.
        self.assertLess(weak_conf, 0.3 + 1e-6)

    def test_competing_profiles_reduce_confidence_and_one_to_one(self):
        device_a = make_device("AA:BB:CC:DD:EE:01", "Phone A", rssi=-60)
        device_b = make_device("AA:BB:CC:DD:EE:02", "Phone B", rssi=-60)
        profile_a = make_profile(
            "pf_a", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        profile_b = make_profile(
            "pf_b", "Bob", "#00ff00", [{"address": "AA:BB:CC:DD:EE:02", "main": True}]
        )
        targets = {
            "gt_1": make_target("gt_1", x=1000, y=1000),
            "gt_2": make_target("gt_2", x=1800, y=1000),
        }
        result = label_targets(
            targets, [device_a, device_b], ROOMS, [profile_a, profile_b], NOW
        )
        labelled = [t["profile_id"] for t in result.values() if t["profile_id"]]
        self.assertEqual(sorted(labelled), ["pf_a", "pf_b"])
        # Each target saw both profiles; competing profiles reduce confidence
        # below the single-profile score.
        lone = label_targets(
            {"gt_1": make_target("gt_1")}, [device_a], ROOMS, [profile_a], NOW
        )["gt_1"]["profile_confidence"]
        for target in result.values():
            self.assertLess(target["profile_confidence"], lone)
            self.assertEqual(len(target["profile_evidence"]["competing_profiles"]), 1)

    def test_single_profile_labels_at_most_one_target(self):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-55)
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        targets = {
            "gt_1": make_target("gt_1", x=1000, y=1000),
            "gt_2": make_target("gt_2", x=1800, y=1000),
        }
        result = label_targets(targets, [device], ROOMS, [profile], NOW)
        labelled = [t for t in result.values() if t["profile_id"]]
        self.assertEqual(len(labelled), 1)

    def test_distance_proximity_affects_score(self):
        # RSSI -59 -> ~1000mm BLE estimate. Target near sensor 0,0 has radar
        # distance ~1414mm; target far away at 2500,2500 has ~3535mm.
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-59)
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        near_target = {"gt_near": make_target("gt_near", x=1000, y=1000)}
        far_target = {"gt_far": make_target("gt_far", x=2500, y=2500)}
        near = label_targets(
            near_target, [device], ROOMS, [profile], NOW
        )["gt_near"]
        far = label_targets(
            far_target, [device], ROOMS, [profile], NOW
        )["gt_far"]
        near_ev = near["profile_evidence"]["devices"][0]
        far_ev = far["profile_evidence"]["devices"][0]
        self.assertGreater(near_ev["distance_factor"], far_ev["distance_factor"])
        self.assertGreater(near["profile_confidence"], far["profile_confidence"])

    def test_estimate_ble_distance(self):
        self.assertAlmostEqual(estimate_ble_distance_mm(-59), 1000.0, places=1)
        self.assertGreater(
            estimate_ble_distance_mm(-80), estimate_ble_distance_mm(-60)
        )

    def test_does_not_mutate_input(self):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-55)
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        targets = {"gt_1": make_target("gt_1")}
        before = copy.deepcopy(targets)
        label_targets(targets, [device], ROOMS, [profile], NOW)
        self.assertEqual(targets, before)


if __name__ == "__main__":
    unittest.main()
