import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from custom_components.prism.core.profiles import (  # noqa: E402
    DISTANCE_FACTOR_MIN,
    DISTANCE_RELATIVE_FACTOR_MIN,
    PROFILE_CONTINUITY_FUTURE_SKEW_SECONDS,
    PROFILE_CONTINUITY_GRACE_SECONDS,
    PROFILE_CONTINUITY_MAX_MULTIPLIER,
    PROFILE_EVIDENCE_WINDOW_SECONDS,
    PROFILE_MIN_CONFIDENCE,
    estimate_ble_distance_mm,
    label_targets,
    update_profile_memory,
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
        main_device = make_device("AA:BB:CC:DD:EE:01", "Main", rssi=-60, age=1.0)
        secondary_device = make_device(
            "AA:BB:CC:DD:EE:02", "Watch", rssi=-60, age=1.0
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

    def test_typical_room_geometries_label_strong_and_weak_rssi(self):
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        # Target 1414 mm from room sensor (0, 0): RSSI -45 estimates ~200 mm
        # (ratio ~0.14) and RSSI -75 estimates ~6310 mm (ratio ~4.46).
        # Typical weak RSSI -80 estimates >10 m in the same geometry. All
        # remain valid single-profile evidence and must label.
        for rssi in (-45, -75, -80):
            device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=rssi, age=1.0)
            target = label_targets(
                {"gt_1": make_target("gt_1", x=1000, y=1000)},
                [device],
                ROOMS,
                [profile],
                NOW,
            )["gt_1"]
            self.assertEqual(target["profile_id"], "pf_1", msg=f"rssi={rssi}")
            self.assertGreaterEqual(
                target["profile_confidence"], PROFILE_MIN_CONFIDENCE
            )
            evidence = target["profile_evidence"]
            self.assertGreaterEqual(
                evidence["raw_profile_score"], PROFILE_MIN_CONFIDENCE
            )
            device_ev = evidence["devices"][0]
            self.assertGreaterEqual(
                device_ev["distance_factor"], DISTANCE_FACTOR_MIN - 1e-4
            )
            self.assertLessEqual(device_ev["distance_factor"], 1.0)
            self.assertGreaterEqual(
                device_ev["relative_distance_factor"],
                DISTANCE_RELATIVE_FACTOR_MIN - 1e-4,
            )

        # A matched distance still keeps near-full proximity factor.
        matched_device = make_device(
            "AA:BB:CC:DD:EE:01", "Phone", rssi=-59, age=1.0
        )
        matched = label_targets(
            {"gt_match": make_target("gt_match", x=600, y=800)},
            [matched_device],
            ROOMS,
            [profile],
            NOW,
        )["gt_match"]
        self.assertEqual(matched["profile_id"], "pf_1")
        matched_ev = matched["profile_evidence"]["devices"][0]
        self.assertGreater(matched_ev["distance_factor"], 0.99)
        self.assertAlmostEqual(matched_ev["distance_ratio"], 1.0, places=2)

    def test_distance_factor_is_smooth_without_cliff(self):
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-60, age=1.0)
        ble_distance = estimate_ble_distance_mm(-60)

        def factor_at_ratio(ratio):
            distance = ble_distance / ratio
            result = label_targets(
                {"gt_1": make_target("gt_1", x=distance, y=0)},
                [device],
                ROOMS,
                [profile],
                NOW,
            )["gt_1"]
            self.assertEqual(result["profile_id"], "pf_1", msg=f"ratio={ratio}")
            return result["profile_evidence"]["devices"][0]["distance_factor"]

        # The old implementation had a hard penalty cliff at both 4x and 1/4x.
        for low_ratio, high_ratio in ((3.9, 4.1), (0.26, 0.24)):
            low = factor_at_ratio(low_ratio)
            high = factor_at_ratio(high_ratio)
            self.assertAlmostEqual(low, high, delta=0.02)
            self.assertGreaterEqual(high, DISTANCE_FACTOR_MIN - 1e-4)

        # Extreme ratios settle smoothly at the floor instead of collapsing.
        extreme = factor_at_ratio(100.0)
        self.assertGreaterEqual(extreme, DISTANCE_FACTOR_MIN - 1e-4)
        self.assertLess(extreme, DISTANCE_FACTOR_MIN + 0.02)

    def test_extreme_mismatch_keeps_valid_single_label_but_competitor_wins(self):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-59, age=1.0)
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        far_target = {"gt_far": make_target("gt_far", x=3000, y=4000)}
        # A sole valid target with an extreme mismatch is still labeled via
        # the floored factor (no competitor to be preferred over it).
        far = label_targets(far_target, [device], ROOMS, [profile], NOW)["gt_far"]
        self.assertEqual(far["profile_id"], "pf_1")
        far_ev = far["profile_evidence"]["devices"][0]
        self.assertEqual(far_ev["relative_distance_factor"], 1.0)
        self.assertGreaterEqual(far_ev["distance_factor"], DISTANCE_FACTOR_MIN - 1e-4)
        self.assertLess(far_ev["distance_factor"], 0.85)

        # With a much better-matching competing target in the same room for
        # the same profile, the mismatch target cannot steal the label.
        matched_target = {"gt_match": make_target("gt_match", x=600, y=800)}
        both = label_targets(
            {**far_target, **matched_target}, [device], ROOMS, [profile], NOW
        )
        self.assertEqual(both["gt_match"]["profile_id"], "pf_1")
        self.assertIsNone(both["gt_far"]["profile_id"])
        matched_ev = both["gt_match"]["profile_evidence"]["devices"][0]
        self.assertGreater(matched_ev["distance_factor"], 0.99)
        self.assertEqual(matched_ev["relative_distance_factor"], 1.0)

    def test_continuity_keeps_previous_target_against_noisy_competitor(self):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-58, age=1.0)
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        targets = {
            "gt_old": make_target("gt_old", x=2000, y=2000),
            "gt_new": make_target("gt_new", x=1400, y=1000),
        }
        # Fresh scoring prefers the target closer to the BLE distance estimate.
        baseline = label_targets(targets, [device], ROOMS, [profile], NOW)
        self.assertEqual(baseline["gt_new"]["profile_id"], "pf_1")
        self.assertIsNone(baseline["gt_old"]["profile_id"])

        previous = {
            "pf_1": {
                "target_id": "gt_old",
                "x": 2000,
                "y": 2000,
                "in_room": "office",
                "last_assigned_ts": NOW - 0.5,
            }
        }
        previous_before = copy.deepcopy(previous)
        result = label_targets(
            targets,
            [device],
            ROOMS,
            [profile],
            NOW,
            previous_assignments=previous,
        )
        self.assertEqual(previous, previous_before)
        old = result["gt_old"]
        self.assertEqual(old["profile_id"], "pf_1")
        self.assertIsNone(result["gt_new"]["profile_id"])
        evidence = old["profile_evidence"]
        continuity = evidence["continuity"]
        self.assertIsNotNone(continuity)
        self.assertTrue(continuity["applied"])
        self.assertEqual(continuity["match"], "same_target")
        self.assertEqual(continuity["previous_target_id"], "gt_old")
        self.assertGreater(evidence["profile_score"], evidence["raw_profile_score"])
        self.assertGreater(
            continuity["score_multiplier"],
            1.0,
        )
        self.assertLessEqual(
            continuity["score_multiplier"], PROFILE_CONTINUITY_MAX_MULTIPLIER
        )

    def test_continuity_multiple_profiles_keep_distinct_one_to_one_targets(self):
        device_a = make_device("AA:BB:CC:DD:EE:01", "Phone A", rssi=-58, age=1.0)
        device_b = make_device("AA:BB:CC:DD:EE:02", "Phone B", rssi=-58, age=1.0)
        profile_a = make_profile(
            "pf_a", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        profile_b = make_profile(
            "pf_b", "Bob", "#00ff00", [{"address": "AA:BB:CC:DD:EE:02", "main": True}]
        )
        targets = {
            "gt_a": make_target("gt_a", x=2000, y=2000),
            "gt_b": make_target("gt_b", x=1400, y=1000),
        }
        previous = {
            "pf_a": {
                "target_id": "gt_a",
                "x": 2000,
                "y": 2000,
                "in_room": "office",
                "last_assigned_ts": NOW - 0.5,
            },
            "pf_b": {
                "target_id": "gt_b",
                "x": 1400,
                "y": 1000,
                "in_room": "office",
                "last_assigned_ts": NOW - 0.5,
            },
        }
        result = label_targets(
            targets,
            [device_a, device_b],
            ROOMS,
            [profile_a, profile_b],
            NOW,
            previous_assignments=previous,
        )
        self.assertEqual(result["gt_a"]["profile_id"], "pf_a")
        self.assertEqual(result["gt_b"]["profile_id"], "pf_b")

    def test_continuity_decays_with_movement_and_teleport(self):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-60, age=1.0)
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        previous = {
            "pf_1": {
                "target_id": "gt_1",
                "x": 1000,
                "y": 1000,
                "in_room": "office",
                "last_assigned_ts": NOW - 0.5,
            }
        }
        moved_near = {"gt_1": make_target("gt_1", x=2000, y=1000)}
        near = label_targets(
            moved_near,
            [device],
            ROOMS,
            [profile],
            NOW,
            previous_assignments=previous,
        )["gt_1"]
        near_cont = near["profile_evidence"]["continuity"]
        self.assertTrue(near_cont["applied"])
        self.assertGreater(near_cont["continuity_factor"], 0.0)
        self.assertLess(near_cont["continuity_factor"], 1.0)
        self.assertGreater(near_cont["score_multiplier"], 1.0)
        self.assertLess(
            near_cont["score_multiplier"], PROFILE_CONTINUITY_MAX_MULTIPLIER
        )

        teleported = {"gt_1": make_target("gt_1", x=3300, y=1000)}
        jumped = label_targets(
            teleported,
            [device],
            ROOMS,
            [profile],
            NOW,
            previous_assignments=previous,
        )["gt_1"]
        jumped_cont = jumped["profile_evidence"]["continuity"]
        self.assertFalse(jumped_cont["applied"])
        self.assertEqual(jumped_cont["continuity_factor"], 0.0)
        self.assertEqual(jumped_cont["score_multiplier"], 1.0)
        self.assertEqual(
            jumped["profile_evidence"]["profile_score"],
            jumped["profile_evidence"]["raw_profile_score"],
        )

    def test_continuity_reacquires_new_target_id_within_grace_only(self):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-62, age=1.0)
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        targets = {"gt_new": make_target("gt_new", x=1200, y=1000)}
        recent_previous = {
            "pf_1": {
                "target_id": "gt_old",
                "x": 1000,
                "y": 1000,
                "in_room": "office",
                "last_assigned_ts": NOW - 1.0,
            }
        }
        reacquired = label_targets(
            targets,
            [device],
            ROOMS,
            [profile],
            NOW,
            previous_assignments=recent_previous,
        )["gt_new"]
        self.assertEqual(reacquired["profile_id"], "pf_1")
        cont = reacquired["profile_evidence"]["continuity"]
        self.assertTrue(cont["applied"])
        self.assertEqual(cont["match"], "reacquired_target")
        self.assertEqual(cont["previous_target_id"], "gt_old")

        expired_previous = {
            "pf_1": {
                **recent_previous["pf_1"],
                "last_assigned_ts": NOW - PROFILE_CONTINUITY_GRACE_SECONDS - 0.5,
            }
        }
        expired = label_targets(
            targets,
            [device],
            ROOMS,
            [profile],
            NOW,
            previous_assignments=expired_previous,
        )["gt_new"]
        expired_cont = expired["profile_evidence"]["continuity"]
        self.assertFalse(expired_cont["applied"])
        self.assertEqual(expired_cont["score_multiplier"], 1.0)

        # Different room is not a spatial reacquisition.
        other_room = {"gt_new": make_target("gt_new", x=1200, y=1000, in_room="office")}
        previous_hall = {
            "pf_1": {
                **recent_previous["pf_1"],
                "in_room": "hall",
            }
        }
        diff_room = label_targets(
            other_room,
            [device],
            ROOMS,
            [profile],
            NOW,
            previous_assignments=previous_hall,
        )["gt_new"]
        diff_cont = diff_room["profile_evidence"]["continuity"]
        self.assertFalse(diff_cont["applied"])
        self.assertEqual(diff_cont["score_multiplier"], 1.0)

        # While the previous target ID still exists, another target cannot
        # inherit its continuity prior.
        both = label_targets(
            {
                "gt_old": make_target("gt_old", x=2400, y=2400),
                "gt_new": make_target("gt_new", x=1200, y=1000),
            },
            [device],
            ROOMS,
            [profile],
            NOW,
            previous_assignments=recent_previous,
        )
        self.assertEqual(both["gt_new"]["profile_id"], "pf_1")
        self.assertIsNotNone(both["gt_new"]["profile_evidence"])
        self.assertIsNone(both["gt_new"]["profile_evidence"]["continuity"])

    def test_continuity_does_not_resurrect_without_evidence_or_profile(self):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-58, age=1.0)
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        targets = {"gt_1": make_target("gt_1")}
        previous = {
            "pf_1": {
                "target_id": "gt_1",
                "x": 1000,
                "y": 1000,
                "in_room": "office",
                "last_assigned_ts": NOW - 0.5,
            }
        }
        no_evidence = label_targets(
            targets, [], ROOMS, [profile], NOW, previous_assignments=previous
        )["gt_1"]
        self.assertIsNone(no_evidence["profile_id"])
        self.assertIsNone(no_evidence["profile_evidence"])

        # Deleted profile is not resurrected from memory.
        deleted = label_targets(
            targets, [device], ROOMS, [], NOW, previous_assignments=previous
        )["gt_1"]
        self.assertIsNone(deleted["profile_id"])

        # Wrong-room evidence cannot use continuity either.
        wrong_room_device = make_device(
            "AA:BB:CC:DD:EE:01", "Phone", area_id="hall"
        )
        wrong_room = label_targets(
            targets,
            [wrong_room_device],
            ROOMS,
            [profile],
            NOW,
            previous_assignments=previous,
        )["gt_1"]
        self.assertIsNone(wrong_room["profile_id"])

    def test_update_profile_memory_updates_grace_prunes_and_is_pure(self):
        target = make_target("gt_1", x=1100, y=1200)
        target["profile_id"] = "pf_1"
        previous = {
            "pf_1": {
                "target_id": "gt_0",
                "x": 900,
                "y": 900,
                "in_room": "office",
                "last_assigned_ts": NOW - 2.0,
            },
            "pf_missing": {
                "target_id": "gt_2",
                "x": 1500,
                "y": 1500,
                "in_room": "office",
                "last_assigned_ts": NOW - 1.0,
            },
            "pf_deleted": {
                "target_id": "gt_3",
                "x": 1500,
                "y": 1500,
                "in_room": "office",
                "last_assigned_ts": NOW - 0.5,
            },
            "pf_expired": {
                "target_id": "gt_4",
                "x": 1500,
                "y": 1500,
                "in_room": "office",
                "last_assigned_ts": NOW - PROFILE_CONTINUITY_GRACE_SECONDS - 1.0,
            },
        }
        previous_before = copy.deepcopy(previous)
        memory = update_profile_memory(
            {"gt_1": target},
            previous,
            NOW,
            valid_profile_ids=["pf_1", "pf_missing", "pf_expired"],
        )
        self.assertEqual(previous, previous_before)
        self.assertNotIn("pf_deleted", memory)
        self.assertNotIn("pf_expired", memory)
        # Missing current label keeps its old timestamp within the grace window.
        self.assertEqual(
            memory["pf_missing"]["last_assigned_ts"], NOW - 1.0
        )
        self.assertEqual(memory["pf_1"]["target_id"], "gt_1")
        self.assertEqual(memory["pf_1"]["x"], 1100)
        self.assertEqual(memory["pf_1"]["y"], 1200)
        self.assertEqual(memory["pf_1"]["in_room"], "office")
        self.assertEqual(memory["pf_1"]["last_assigned_ts"], NOW)
        self.assertEqual(memory["pf_1"]["updated_ts"], NOW)

        later = update_profile_memory(
            {},
            memory,
            NOW + PROFILE_CONTINUITY_GRACE_SECONDS + 1.0,
            valid_profile_ids=["pf_1", "pf_missing"],
        )
        self.assertEqual(later, {})

    def test_continuity_malformed_entries_and_legacy_timestamp_are_safe(self):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-58, age=1.0)
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        targets = {"gt_1": make_target("gt_1", x=1000, y=1000)}
        malformed = [
            None,
            [],
            "legacy",
            {"pf_1": None},
            {"pf_1": "not-a-mapping"},
            {"pf_1": {}},
            {"pf_1": {"target_id": "gt_1", "x": "bad", "y": None}},
            {
                "pf_1": {
                    "target_id": "gt_1",
                    "x": float("nan"),
                    "y": 1000,
                    "in_room": "office",
                    "last_assigned_ts": NOW - 0.5,
                }
            },
            {
                "pf_1": {
                    "target_id": "gt_1",
                    "x": True,
                    "y": 1000,
                    "in_room": "office",
                    "last_assigned_ts": NOW - 0.5,
                }
            },
        ]
        for previous in malformed:
            result = label_targets(
                targets,
                [device],
                ROOMS,
                [profile],
                NOW,
                previous_assignments=previous,
            )["gt_1"]
            evidence = result["profile_evidence"]
            if evidence is not None:
                self.assertIsNone(evidence["continuity"])
            # malformed memory inputs are pruned without crashing.
            self.assertEqual(
                update_profile_memory(
                    {}, previous, NOW, valid_profile_ids=["pf_1"]
                ),
                {},
            )

        # Legacy ``updated_ts`` alias remains accepted and decays normally.
        legacy = {
            "pf_1": {
                "target_id": "gt_1",
                "x": 1000,
                "y": 1000,
                "in_room": "office",
                "updated_ts": NOW - 4.0,
            }
        }
        result = label_targets(
            targets,
            [device],
            ROOMS,
            [profile],
            NOW,
            previous_assignments=legacy,
        )["gt_1"]
        continuity = result["profile_evidence"]["continuity"]
        self.assertTrue(continuity["applied"])
        self.assertAlmostEqual(continuity["time_factor"], 0.5, places=2)
        self.assertAlmostEqual(
            continuity["score_multiplier"],
            1.0 + (PROFILE_CONTINUITY_MAX_MULTIPLIER - 1.0) * 0.5,
            places=2,
        )

        # Continuity time decay uses anchor_ts, not the freshly confirmed
        # last_assigned_ts; malformed anchor_ts falls back defensively.
        anchored = {
            "pf_1": {
                "target_id": "gt_1",
                "x": 1000,
                "y": 1000,
                "in_room": "office",
                "last_assigned_ts": NOW - 0.5,
                "anchor_ts": NOW - 4.0,
            }
        }
        anchored_result = label_targets(
            targets,
            [device],
            ROOMS,
            [profile],
            NOW,
            previous_assignments=anchored,
        )["gt_1"]
        anchored_continuity = anchored_result["profile_evidence"]["continuity"]
        self.assertAlmostEqual(anchored_continuity["age_seconds"], 4.0, places=1)
        self.assertAlmostEqual(anchored_continuity["time_factor"], 0.5, places=2)

        # Malformed anchor falls back to the assignment timestamp (0.5s old).
        bad_anchor_result = label_targets(
            targets,
            [device],
            ROOMS,
            [profile],
            NOW,
            previous_assignments={
                "pf_1": {
                    **anchored["pf_1"],
                    "anchor_ts": "not-a-timestamp",
                }
            },
        )["gt_1"]
        bad_anchor_continuity = bad_anchor_result["profile_evidence"]["continuity"]
        self.assertAlmostEqual(bad_anchor_continuity["age_seconds"], 0.5, places=1)

    def test_update_profile_memory_prunes_malformed_retained_entries(self):
        base = {
            "target_id": "gt_1",
            "x": 1000,
            "y": 1000,
            "in_room": "office",
            "anchor_ts": NOW - 2.0,
            "last_assigned_ts": NOW - 1.0,
            "updated_ts": NOW - 1.0,
        }
        missing_target = copy.deepcopy(base)
        missing_target.pop("target_id")
        missing_x = copy.deepcopy(base)
        missing_x.pop("x")
        missing_y = copy.deepcopy(base)
        missing_y.pop("y")
        previous = {
            "pf_valid": copy.deepcopy(base),
            "pf_missing_target": missing_target,
            "pf_empty_target": {**base, "target_id": ""},
            "pf_blank_target": {**base, "target_id": "   "},
            "pf_bool_target": {**base, "target_id": True},
            "pf_missing_x": missing_x,
            "pf_missing_y": missing_y,
            "pf_string_x": {**base, "x": "1000"},
            "pf_nan_y": {**base, "y": float("nan")},
            "pf_inf_x": {**base, "x": float("inf")},
            "pf_bool_x": {**base, "x": True},
            "pf_bad_room": {**base, "in_room": 123},
        }
        before = copy.deepcopy(previous)
        memory = update_profile_memory(
            {}, previous, NOW, valid_profile_ids=list(previous)
        )
        self.assertEqual(previous, before)
        self.assertEqual(memory, {"pf_valid": base})

    def test_continuity_missing_or_unparseable_timestamp_gets_no_prior(self):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-58, age=1.0)
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        targets = {"gt_1": make_target("gt_1", x=1000, y=1000)}
        for timestamp in (
            None,
            True,
            False,
            float("nan"),
            float("inf"),
            float("-inf"),
            "not-a-timestamp",
            object(),
        ):
            entry = {
                "target_id": "gt_1",
                "x": 1000,
                "y": 1000,
                "in_room": "office",
            }
            if timestamp is not None:
                entry["last_assigned_ts"] = timestamp
            result = label_targets(
                targets,
                [device],
                ROOMS,
                [profile],
                NOW,
                previous_assignments={"pf_1": entry},
            )["gt_1"]
            self.assertIsNotNone(result["profile_evidence"], msg=repr(timestamp))
            self.assertIsNone(
                result["profile_evidence"]["continuity"], msg=repr(timestamp)
            )
            self.assertEqual(
                result["profile_evidence"]["profile_score"],
                result["profile_evidence"]["raw_profile_score"],
                msg=repr(timestamp),
            )
            self.assertNotIn(
                "pf_1",
                update_profile_memory(
                    {}, {"pf_1": entry}, NOW, valid_profile_ids=["pf_1"]
                ),
            )

    def test_continuity_future_timestamps_expire_beyond_skew(self):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-58, age=1.0)
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        targets = {"gt_1": make_target("gt_1", x=1000, y=1000)}
        base = {
            "target_id": "gt_1",
            "x": 1000,
            "y": 1000,
            "in_room": "office",
        }
        far_future = {
            "pf_1": {
                **base,
                "last_assigned_ts": NOW
                + PROFILE_CONTINUITY_FUTURE_SKEW_SECONDS
                + 10.0,
            }
        }
        result = label_targets(
            targets,
            [device],
            ROOMS,
            [profile],
            NOW,
            previous_assignments=far_future,
        )["gt_1"]
        continuity = result["profile_evidence"]["continuity"]
        self.assertIsNotNone(continuity)
        self.assertFalse(continuity["applied"])
        self.assertEqual(continuity["continuity_factor"], 0.0)
        self.assertEqual(continuity["score_multiplier"], 1.0)
        self.assertEqual(
            result["profile_evidence"]["profile_score"],
            result["profile_evidence"]["raw_profile_score"],
        )
        # Future timestamps beyond skew are pruned instead of persisting.
        self.assertEqual(
            update_profile_memory(
                {}, far_future, NOW, valid_profile_ids=["pf_1"]
            ),
            {},
        )
        far_future_anchor = {
            "pf_1": {
                **base,
                "last_assigned_ts": NOW - 0.5,
                "anchor_ts": NOW
                + PROFILE_CONTINUITY_FUTURE_SKEW_SECONDS
                + 10.0,
            }
        }
        anchored_result = label_targets(
            targets,
            [device],
            ROOMS,
            [profile],
            NOW,
            previous_assignments=far_future_anchor,
        )["gt_1"]
        anchored_continuity = anchored_result["profile_evidence"]["continuity"]
        self.assertFalse(anchored_continuity["applied"])
        self.assertEqual(anchored_continuity["score_multiplier"], 1.0)

        # Small clock skew within tolerance still applies normal continuity.
        slight_future = {
            "pf_1": {
                **base,
                "last_assigned_ts": NOW
                + PROFILE_CONTINUITY_FUTURE_SKEW_SECONDS
                - 0.5,
            }
        }
        near = label_targets(
            targets,
            [device],
            ROOMS,
            [profile],
            NOW,
            previous_assignments=slight_future,
        )["gt_1"]
        near_cont = near["profile_evidence"]["continuity"]
        self.assertTrue(near_cont["applied"])
        self.assertGreater(near_cont["score_multiplier"], 1.0)
        self.assertIn(
            "pf_1",
            update_profile_memory(
                {}, slight_future, NOW, valid_profile_ids=["pf_1"]
            ),
        )

    def test_continuity_reacquire_requires_matching_non_empty_rooms(self):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-58, age=1.0)
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        targets = {"gt_new": make_target("gt_new", x=1000, y=1000)}
        for previous_room in ("", None, "office"):
            previous = {
                "pf_1": {
                    "target_id": "gt_old",
                    "x": 1000,
                    "y": 1000,
                    "in_room": previous_room,
                    "last_assigned_ts": NOW - 1.0,
                }
            }
            expected_applied = previous_room == "office"
            result = label_targets(
                targets,
                [device],
                ROOMS,
                [profile],
                NOW,
                previous_assignments=previous,
            )["gt_new"]
            continuity = result["profile_evidence"]["continuity"]
            self.assertEqual(continuity["applied"], expected_applied)
            self.assertEqual(continuity["score_multiplier"] > 1.0, expected_applied)

    def test_update_profile_memory_skips_malformed_and_prunes_invalid_profiles(self):
        target = make_target("gt_1", x=1000, y=1000)
        target["profile_id"] = "pf_1"
        previous = {
            "pf_1": {"target_id": "gt_0", "x": 1, "y": 2, "last_assigned_ts": NOW - 1},
            "pf_removed": {
                "target_id": "gt_2",
                "x": 1,
                "y": 2,
                "last_assigned_ts": NOW - 1,
            },
            "pf_bad_entry": "oops",
            "pf_bool_ts": {
                "target_id": "gt_3",
                "x": 1,
                "y": 2,
                "last_assigned_ts": True,
            },
            "pf_nan_ts": {
                "target_id": "gt_4",
                "x": 1,
                "y": 2,
                "last_assigned_ts": float("nan"),
            },
            "pf_inf_ts": {
                "target_id": "gt_5",
                "x": 1,
                "y": 2,
                "last_assigned_ts": float("inf"),
            },
            "": {"target_id": "gt_6", "last_assigned_ts": NOW},
        }
        before = copy.deepcopy(previous)
        memory = update_profile_memory(
            {"gt_1": target}, previous, NOW, valid_profile_ids=["pf_1"]
        )
        self.assertEqual(previous, before)
        self.assertEqual(list(memory), ["pf_1"])
        self.assertEqual(memory["pf_1"]["target_id"], "gt_1")
        self.assertEqual(memory["pf_1"]["last_assigned_ts"], NOW)

        # Empty valid_profile_ids prunes every previous/labelled entry.
        self.assertEqual(
            update_profile_memory(
                {"gt_1": target}, previous, NOW, valid_profile_ids=[]
            ),
            {},
        )

    def test_continuity_does_not_rescue_raw_below_min_confidence(self):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-85, age=1.0)
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        target = {"gt_1": make_target("gt_1", x=1000, y=1000)}
        baseline = label_targets(target, [device], ROOMS, [profile], NOW)["gt_1"]
        self.assertIsNone(baseline["profile_id"])
        self.assertIsNone(baseline["profile_evidence"])

        previous = {
            "pf_1": {
                "target_id": "gt_1",
                "x": 1000,
                "y": 1000,
                "in_room": "office",
                "anchor_ts": NOW,
                "last_assigned_ts": NOW,
            }
        }
        result = label_targets(
            target,
            [device],
            ROOMS,
            [profile],
            NOW,
            previous_assignments=previous,
        )["gt_1"]
        # Even fresh continuity cannot promote raw evidence below the minimum.
        self.assertIsNone(result["profile_id"])
        self.assertIsNone(result["profile_evidence"])

    def test_continuity_reacquire_still_enforces_one_target_per_profile(self):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-59, age=1.0)
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        previous = {
            "pf_1": {
                "target_id": "gt_gone",
                "x": 1000,
                "y": 1000,
                "in_room": "office",
                "last_assigned_ts": NOW - 1.0,
            }
        }
        targets = {
            "gt_new_a": make_target("gt_new_a", x=1100, y=1000),
            "gt_new_b": make_target("gt_new_b", x=1150, y=1000),
        }
        result = label_targets(
            targets,
            [device],
            ROOMS,
            [profile],
            NOW,
            previous_assignments=previous,
        )
        labelled = [
            target_id
            for target_id, target in result.items()
            if target["profile_id"] == "pf_1"
        ]
        self.assertEqual(len(labelled), 1)
        self.assertIsNotNone(
            result[labelled[0]]["profile_evidence"]["continuity"]
        )

    def test_continuity_reacquire_boundary_decay(self):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=-59, age=1.0)
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        previous = {
            "pf_1": {
                "target_id": "gt_gone",
                "x": 1000,
                "y": 1000,
                "in_room": "office",
                "last_assigned_ts": NOW - 1.0,
            }
        }
        for dx, expect_applied in ((500, True), (850, True), (1200, False)):
            target = {"gt_new": make_target("gt_new", x=1000 + dx, y=1000)}
            result = label_targets(
                target,
                [device],
                ROOMS,
                [profile],
                NOW,
                previous_assignments=previous,
            )["gt_new"]
            self.assertIsNotNone(result["profile_evidence"])
            continuity = result["profile_evidence"]["continuity"]
            self.assertEqual(continuity["applied"], expect_applied, msg=f"dx={dx}")
            if dx == 850:
                self.assertAlmostEqual(
                    continuity["spatial_factor"], 0.5, delta=0.01
                )
            if dx == 1200:
                self.assertEqual(continuity["score_multiplier"], 1.0)


    def test_update_profile_memory_anchor_retention_and_refresh(self):
        previous = {
            "pf_1": {
                "target_id": "gt_1",
                "x": 1000,
                "y": 1000,
                "in_room": "office",
                "anchor_ts": NOW - 3.0,
                "last_assigned_ts": NOW - 1.0,
                "updated_ts": NOW - 1.0,
            }
        }
        target = make_target("gt_1", x=1000, y=1000)
        target["profile_id"] = "pf_1"
        target["profile_evidence"] = {"raw_supported": False}
        retained = update_profile_memory(
            {"gt_1": target}, previous, NOW, valid_profile_ids=["pf_1"]
        )
        # Continuity-only retention refreshes confirmation time, not anchor.
        self.assertEqual(retained["pf_1"]["anchor_ts"], NOW - 3.0)
        self.assertEqual(retained["pf_1"]["last_assigned_ts"], NOW)
        self.assertEqual(retained["pf_1"]["updated_ts"], NOW)

        target["profile_evidence"] = {"raw_supported": True}
        refreshed = update_profile_memory(
            {"gt_1": target}, previous, NOW, valid_profile_ids=["pf_1"]
        )
        # Raw-supported win refreshes the continuity anchor.
        self.assertEqual(refreshed["pf_1"]["anchor_ts"], NOW)

        # Missing raw_supported metadata keeps the prior anchor (legacy maps).
        target.pop("profile_evidence")
        legacy = update_profile_memory(
            {"gt_1": target}, previous, NOW, valid_profile_ids=["pf_1"]
        )
        self.assertEqual(legacy["pf_1"]["anchor_ts"], NOW - 3.0)

        # Changed target ID starts a fresh anchor.
        changed_target = make_target("gt_2", x=1200, y=1000)
        changed_target["profile_id"] = "pf_1"
        changed = update_profile_memory(
            {"gt_2": changed_target}, previous, NOW, valid_profile_ids=["pf_1"]
        )
        self.assertEqual(changed["pf_1"]["target_id"], "gt_2")
        self.assertEqual(changed["pf_1"]["anchor_ts"], NOW)

        # Malformed anchor falls back to assignment timestamp defensively.
        malformed = copy.deepcopy(previous)
        malformed["pf_1"]["anchor_ts"] = float("nan")
        fallback = update_profile_memory(
            {"gt_1": target}, malformed, NOW, valid_profile_ids=["pf_1"]
        )
        self.assertEqual(fallback["pf_1"]["anchor_ts"], NOW - 1.0)

    def _device_at(self, now, rssi=-75):
        device = make_device("AA:BB:CC:DD:EE:01", "Phone", rssi=rssi, age=1.0)
        seen = now_iso(now - 1.0)
        device["last_seen"] = seen
        for sighting in device["scanners"].values():
            sighting["last_seen"] = seen
        return device

    def test_continuity_anchor_ages_for_wrong_prior_and_switches(self):
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        targets = {
            "gt_old": make_target("gt_old", x=1400, y=0),
            "gt_new": make_target("gt_new", x=2400, y=0),
        }
        baseline = label_targets(
            targets, [self._device_at(NOW)], ROOMS, [profile], NOW
        )
        # Noisy case: raw evidence favors gt_new (~0.438) over gt_old (~0.342).
        self.assertEqual(baseline["gt_new"]["profile_id"], "pf_1")
        self.assertAlmostEqual(
            baseline["gt_new"]["profile_evidence"]["raw_profile_score"],
            0.438,
            delta=0.01,
        )

        start = NOW
        memory = {
            "pf_1": {
                "target_id": "gt_old",
                "x": 1400,
                "y": 0,
                "in_room": "office",
                "anchor_ts": start,
                "last_assigned_ts": start,
                "updated_ts": start,
            }
        }
        first = label_targets(
            targets,
            [self._device_at(start + 0.5)],
            ROOMS,
            [profile],
            start + 0.5,
            previous_assignments=memory,
        )
        old = first["gt_old"]
        self.assertEqual(old["profile_id"], "pf_1")
        self.assertAlmostEqual(
            old["profile_evidence"]["raw_profile_score"], 0.342, delta=0.01
        )
        self.assertFalse(old["profile_evidence"]["raw_supported"])
        continuity = old["profile_evidence"]["continuity"]
        self.assertTrue(continuity["applied"])
        self.assertLessEqual(
            continuity["score_multiplier"], PROFILE_CONTINUITY_MAX_MULTIPLIER
        )
        memory = update_profile_memory(
            first, memory, start + 0.5, valid_profile_ids=["pf_1"]
        )
        # Continuity-only retention does not refresh the anchor.
        self.assertEqual(memory["pf_1"]["target_id"], "gt_old")
        self.assertEqual(memory["pf_1"]["anchor_ts"], start)
        self.assertEqual(memory["pf_1"]["last_assigned_ts"], start + 0.5)

        # Repeated ticks age the anchor until the clearly better raw candidate
        # legitimately wins well before/at grace expiry.
        switch_time = None
        for step in range(1, 20):
            now_ts = start + step * 0.5
            result = label_targets(
                targets,
                [self._device_at(now_ts)],
                ROOMS,
                [profile],
                now_ts,
                previous_assignments=memory,
            )
            old_target = result["gt_old"]
            new_target = result["gt_new"]
            if old_target["profile_id"] == "pf_1":
                old_cont = old_target["profile_evidence"]["continuity"]
                self.assertTrue(old_cont["applied"])
                self.assertEqual(memory["pf_1"]["anchor_ts"], start)
                self.assertFalse(old_target["profile_evidence"]["raw_supported"])
            else:
                self.assertEqual(new_target["profile_id"], "pf_1")
                self.assertTrue(new_target["profile_evidence"]["raw_supported"])
                if switch_time is None:
                    switch_time = now_ts
            memory = update_profile_memory(
                result, memory, now_ts, valid_profile_ids=["pf_1"]
            )
            if switch_time is not None and now_ts >= switch_time + 2.0:
                break

        self.assertIsNotNone(switch_time)
        self.assertGreater(switch_time, start)
        self.assertLessEqual(switch_time, start + PROFILE_CONTINUITY_GRACE_SECONDS)
        self.assertEqual(memory["pf_1"]["target_id"], "gt_new")
        self.assertEqual(memory["pf_1"]["anchor_ts"], memory["pf_1"]["last_assigned_ts"])
        self.assertGreaterEqual(
            memory["pf_1"]["last_assigned_ts"], switch_time
        )

    def test_continuity_raw_supported_prior_persists_beyond_grace(self):
        profile = make_profile(
            "pf_1", "Alice", "#ff0000", [{"address": "AA:BB:CC:DD:EE:01", "main": True}]
        )
        targets = {
            "gt_old": make_target("gt_old", x=3000, y=0),
            "gt_new": make_target("gt_new", x=1000, y=0),
        }
        start = NOW
        memory = {
            "pf_1": {
                "target_id": "gt_old",
                "x": 3000,
                "y": 0,
                "in_room": "office",
                "anchor_ts": start,
                "last_assigned_ts": start,
                "updated_ts": start,
            }
        }
        for step in range(1, 13):
            now_ts = start + step
            result = label_targets(
                targets,
                [self._device_at(now_ts)],
                ROOMS,
                [profile],
                now_ts,
                previous_assignments=memory,
            )
            old = result["gt_old"]
            self.assertEqual(old["profile_id"], "pf_1", msg=f"step={step}")
            evidence = old["profile_evidence"]
            self.assertTrue(evidence["raw_supported"])
            self.assertTrue(evidence["continuity"]["applied"])
            self.assertGreater(evidence["continuity"]["score_multiplier"], 1.0)
            memory = update_profile_memory(
                result, memory, now_ts, valid_profile_ids=["pf_1"]
            )
            # Raw-supported prior refreshed its anchor each tick.
            self.assertEqual(memory["pf_1"]["target_id"], "gt_old")
            self.assertEqual(memory["pf_1"]["anchor_ts"], now_ts)
        self.assertGreater(now_ts - start, PROFILE_CONTINUITY_GRACE_SECONDS)

    def test_continuity_rank_beats_capped_raw_competitor_regardless_of_id_order(self):
        rooms = {
            "room_a": {
                "name": "Room A",
                "polygon": [
                    {"x": 0, "y": 0},
                    {"x": 3000, "y": 0},
                    {"x": 3000, "y": 3000},
                    {"x": 0, "y": 3000},
                ],
                "sensors": [{"id": "s1", "x": 0, "y": 0, "rotation_degrees": 0}],
            },
            "room_b": {
                "name": "Room B",
                "polygon": [
                    {"x": 0, "y": 0},
                    {"x": 3000, "y": 0},
                    {"x": 3000, "y": 3000},
                    {"x": 0, "y": 3000},
                ],
                "sensors": [{"id": "s2", "x": 0, "y": 0, "rotation_degrees": 0}],
            },
        }
        device = make_device(
            "AA:BB:CC:DD:EE:01",
            "Phone",
            area_id="room_a",
            rssi=-40,
            age=0.0,
            source="scanner-a",
        )
        device["scanners"]["scanner-b"] = {
            **device["scanners"]["scanner-a"],
            "area_id": "room_b",
            "area_name": "Room B",
        }
        profile = make_profile(
            "pf_1",
            "Alice",
            "#ff0000",
            [{"address": "AA:BB:CC:DD:EE:01", "main": True}],
        )
        # rssi=-40 estimates ~112.2 mm BLE distance. The raw competitor sits
        # exactly there (raw score 1.0); the continuity target gets ~0.917 raw
        # which is boosted to ~1.284 and must win despite lexicographic ID ties
        # at capped display confidence 1.0.
        for high_id, low_id in (("gt_z", "gt_a"), ("gt_a", "gt_z")):
            targets = {
                high_id: make_target(high_id, x=78.0, y=0.0, in_room="room_b"),
                low_id: make_target(low_id, x=112.2, y=0.0, in_room="room_a"),
            }
            previous = {
                "pf_1": {
                    "target_id": high_id,
                    "x": 78.0,
                    "y": 0.0,
                    "in_room": "room_b",
                    "anchor_ts": NOW,
                    "last_assigned_ts": NOW,
                }
            }
            result = label_targets(
                targets,
                [device],
                rooms,
                [profile],
                NOW,
                previous_assignments=previous,
            )
            high = result[high_id]
            low = result[low_id]
            self.assertEqual(high["profile_id"], "pf_1", msg=f"ids={high_id},{low_id}")
            self.assertEqual(high["profile_confidence"], 1.0)
            self.assertAlmostEqual(
                high["profile_evidence"]["raw_profile_score"], 0.917, delta=0.01
            )
            self.assertGreater(
                high["profile_evidence"]["profile_rank_score"], 1.0
            )
            self.assertIsNone(low["profile_id"])
            self.assertIsNone(low["profile_evidence"])

    def test_continuity_ranks_two_above_one_candidates_before_capping(self):
        device = make_device(
            "AA:BB:CC:DD:EE:01", "Phone", rssi=-40, age=0.0
        )
        profile = make_profile(
            "pf_1",
            "Alice",
            "#ff0000",
            [{"address": "AA:BB:CC:DD:EE:01", "main": True}],
        )
        previous = {
            "pf_1": {
                "target_id": "gt_gone",
                "x": 112.2,
                "y": 0.0,
                "in_room": "office",
                "anchor_ts": NOW,
                "last_assigned_ts": NOW,
            }
        }
        for high_id, low_id in (("gt_z", "gt_a"), ("gt_a", "gt_z")):
            targets = {
                high_id: make_target(high_id, x=112.2, y=0.0),
                low_id: make_target(low_id, x=150.0, y=0.0),
            }
            result = label_targets(
                targets,
                [device],
                ROOMS,
                [profile],
                NOW,
                previous_assignments=previous,
            )
            high = result[high_id]
            low = result[low_id]
            self.assertEqual(high["profile_id"], "pf_1", msg=f"ids={high_id},{low_id}")
            self.assertEqual(high["profile_confidence"], 1.0)
            self.assertGreater(
                high["profile_evidence"]["profile_rank_score"], 1.0
            )
            self.assertEqual(
                high["profile_evidence"]["continuity"]["match"], "reacquired_target"
            )
            self.assertIsNone(low["profile_id"])
            self.assertIsNone(low["profile_evidence"])

    def test_continuity_is_bounded_tiebreaker_for_clear_raw_winner(self):
        profile_weak = make_profile(
            "pf_weak",
            "Weak",
            "#ff0000",
            [{"address": "AA:BB:CC:DD:EE:01", "main": True}],
        )
        profile_strong = make_profile(
            "pf_strong",
            "Strong",
            "#00ff00",
            [{"address": "AA:BB:CC:DD:EE:02", "main": True}],
        )
        weak_device = make_device(
            "AA:BB:CC:DD:EE:01", "Weak", rssi=-83, age=0.0
        )
        strong_device = make_device(
            "AA:BB:CC:DD:EE:02", "Strong", rssi=-45, age=0.0
        )
        targets = {"gt_1": make_target("gt_1", x=100, y=173)}
        baseline = label_targets(
            targets,
            [weak_device, strong_device],
            ROOMS,
            [profile_weak, profile_strong],
            NOW,
        )["gt_1"]
        self.assertEqual(baseline["profile_id"], "pf_strong")
        self.assertGreaterEqual(
            baseline["profile_evidence"]["raw_profile_score"], 0.95
        )
        competing = {
            item["profile_id"]: item
            for item in baseline["profile_evidence"]["competing_profiles"]
        }
        self.assertIn("pf_weak", competing)
        self.assertLess(competing["pf_weak"]["raw_score"], 0.35)
        self.assertLess(competing["pf_weak"]["score"], 1.0)
        self.assertLessEqual(baseline["profile_confidence"], 1.0)

        # Fresh continuity on the weak profile (~0.30 raw) times 1.4 max is
        # still far below the strong ~1.0 raw candidate and cannot steal it.
        previous = {
            "pf_weak": {
                "target_id": "gt_1",
                "x": 100,
                "y": 173,
                "in_room": "office",
                "anchor_ts": NOW,
                "last_assigned_ts": NOW,
            }
        }
        result = label_targets(
            targets,
            [weak_device, strong_device],
            ROOMS,
            [profile_weak, profile_strong],
            NOW,
            previous_assignments=previous,
        )["gt_1"]
        self.assertEqual(result["profile_id"], "pf_strong")
        self.assertLessEqual(result["profile_confidence"], 1.0)
        competing = {
            item["profile_id"]: item
            for item in result["profile_evidence"]["competing_profiles"]
        }
        self.assertLess(competing["pf_weak"]["score"], 0.5)


if __name__ == "__main__":
    unittest.main()
