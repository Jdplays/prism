import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from custom_components.prism.core.store import TrackingStore  # noqa: E402
from custom_components.prism.core.timeutil import now_iso  # noqa: E402
from custom_components.prism.core.tracker import (  # noqa: E402
    TargetTracker,
    TARGET_TTL_SECONDS,
)


def make_observation(obs_id, x, y, ts, sensor="sensor-1", room="room-a"):
    return {
        "id": obs_id,
        "x": x,
        "y": y,
        "raw_x": x,
        "raw_y": y,
        "source_room": "office",
        "source_sensor": sensor,
        "source_target_id": 1,
        "in_room": room,
        "valid": True,
        "last_seen": now_iso(ts),
    }


class TargetTrackerTests(unittest.TestCase):
    def test_target_ids_persist_across_position_updates(self):
        tracker = TargetTracker()
        now = 1000.0
        first = tracker.update(
            {"a": make_observation("a", 1000, 1000, now)}, now
        )
        self.assertEqual(len(first), 1)
        target_id = next(iter(first))
        self.assertTrue(target_id.startswith("gt_"))
        self.assertEqual(len(target_id), len("gt_") + 12)

        second = tracker.update(
            {"a": make_observation("a", 1400, 1000, now + 0.1)}, now + 0.1
        )
        self.assertIn(target_id, second)
        self.assertAlmostEqual(second[target_id]["x"], 1400)

    def test_multiple_targets_keep_identity(self):
        tracker = TargetTracker()
        now = 1000.0
        first = tracker.update(
            {
                "office": make_observation("office", 1000, 1000, now),
                "hallway": make_observation("hallway", 5000, 5000, now),
            },
            now,
        )
        self.assertEqual(len(first), 2)
        by_pos = {
            (round(t["x"]), round(t["y"])): tid for tid, t in first.items()
        }
        office_id = by_pos[(1000, 1000)]
        hallway_id = by_pos[(5000, 5000)]
        self.assertNotEqual(office_id, hallway_id)

        second = tracker.update(
            {
                "office": make_observation("office", 1050, 1000, now + 0.1),
                "hallway": make_observation("hallway", 4950, 5000, now + 0.1),
            },
            now + 0.1,
        )
        self.assertAlmostEqual(second[office_id]["x"], 1050)
        self.assertAlmostEqual(second[hallway_id]["x"], 4950)

    def test_target_expires_without_observations_and_gets_new_id(self):
        tracker = TargetTracker()
        now = 1000.0
        first = tracker.update(
            {
                "office": make_observation("office", 1000, 1000, now),
                "hallway": make_observation("hallway", 5000, 5000, now),
            },
            now,
        )
        office_id = target_at(first, 1000, 1000)
        hallway_id = target_at(first, 5000, 5000)

        tick = now + 0.1
        second = first
        while tick <= now + TARGET_TTL_SECONDS + 1.0:
            second = tracker.update(
                {"hallway": make_observation("hallway", 5000, 5000, tick)},
                tick,
            )
            tick += 0.1
        reappear_at = tick
        self.assertEqual(len(second), 1)
        self.assertIn(hallway_id, second)

        third = tracker.update(
            {
                "office": make_observation("office", 1000, 1000, reappear_at),
                "hallway": make_observation(
                    "hallway", 5000, 5000, reappear_at
                ),
            },
            reappear_at,
        )
        new_office_id = target_at(third, 1000, 1000)
        self.assertNotEqual(new_office_id, office_id)
        self.assertNotIn(office_id, third)
        self.assertIn(hallway_id, third)

    def test_target_can_move_without_losing_identity(self):
        tracker = TargetTracker()
        now = 1000.0
        first = tracker.update(
            {"a": make_observation("a", 1000, 1000, now)}, now
        )
        target_id = next(iter(first))
        second = tracker.update(
            {"a": make_observation("a", 1700, 1000, now + 0.1)}, now + 0.1
        )
        self.assertIn(target_id, second)
        self.assertAlmostEqual(second[target_id]["x"], 1700)

    def test_same_sensor_close_observations_cluster(self):
        tracker = TargetTracker()
        now = 1000.0
        obs1 = make_observation("s-a", 1000, 1000, now, sensor="radar")
        obs2 = make_observation("s-b", 1200, 1000, now, sensor="radar")
        targets = tracker.update({obs1["id"]: obs1, obs2["id"]: obs2}, now)
        self.assertEqual(len(targets), 1)
        target = next(iter(targets.values()))
        self.assertAlmostEqual(target["x"], 1100)
        self.assertEqual(target["confidence"], 0.5)
        self.assertEqual(target["observation_ids"], sorted([obs1["id"], obs2["id"]]))

    def test_cluster_requires_time_window(self):
        tracker = TargetTracker()
        now = 1000.0
        obs1 = make_observation("a", 1000, 1000, now, sensor="radar")
        obs2 = make_observation(
            "b", 1000, 1000, now + 0.6, sensor="radar"
        )
        targets = tracker.update({obs1["id"]: obs1, obs2["id"]: obs2}, now + 0.6)
        # obs1 is expired in the store path, but tracker itself clusters both
        # only if within window; here time delta > 500ms -> 2 targets.
        self.assertEqual(len(targets), 2)

    def test_cluster_confidence_uses_distinct_sensors_with_cap(self):
        now = 1000.0
        observations = {}
        for index, sensor in enumerate(("s1", "s2", "s3")):
            obs = make_observation(
                f"o{index}", 1000, 1000, now, sensor=sensor
            )
            observations[obs["id"]] = obs
        targets = TargetTracker().update(observations, now)
        self.assertEqual(len(targets), 1)
        self.assertEqual(next(iter(targets.values()))["confidence"], 0.95)

    def test_cluster_confidence_counts_room_and_sensor_pairs(self):
        now = 1000.0
        first = make_observation("a", 1000, 1000, now, sensor="radar")
        first["source_room"] = "office"
        second = make_observation("b", 1050, 1000, now, sensor="radar")
        second["source_room"] = "hall"
        targets = TargetTracker().update(
            {first["id"]: first, second["id"]: second}, now
        )
        self.assertEqual(len(targets), 1)
        self.assertEqual(next(iter(targets.values()))["confidence"], 0.75)

        same_room = make_observation("c", 1000, 1000, now, sensor="radar")
        same_room["source_room"] = "office"
        same_room2 = make_observation("d", 1050, 1000, now, sensor="radar")
        same_room2["source_room"] = "office"
        targets = TargetTracker().update(
            {same_room["id"]: same_room, same_room2["id"]: same_room2}, now
        )
        self.assertEqual(next(iter(targets.values()))["confidence"], 0.5)

    def test_recent_id_cache_is_bounded_and_unique(self):
        from custom_components.prism.core.tracker import RECENT_ID_CACHE_SIZE

        tracker = TargetTracker()
        ids = {tracker._new_id() for _ in range(RECENT_ID_CACHE_SIZE + 25)}
        self.assertEqual(len(ids), RECENT_ID_CACHE_SIZE + 25)
        self.assertEqual(len(tracker._recent_ids), RECENT_ID_CACHE_SIZE)
        self.assertEqual(len(tracker._recent_id_set), RECENT_ID_CACHE_SIZE)
        self.assertEqual(set(tracker._recent_ids), tracker._recent_id_set)

    def test_room_majority_and_deterministic_tie(self):
        now = 1000.0
        observations = {
            "a": make_observation("a", 1000, 1000, now, sensor="s1", room="room-b"),
            "b": make_observation("b", 1050, 1000, now, sensor="s2", room="room-a"),
        }
        targets = TargetTracker().update(observations, now)
        self.assertEqual(next(iter(targets.values()))["in_room"], "room-a")


def target_at(targets, x, y):
    for target_id, target in targets.items():
        if abs(target["x"] - x) < 1e-6 and abs(target["y"] - y) < 1e-6:
            return target_id
    raise AssertionError(f"no target at {x},{y}")


class TrackingStoreTests(unittest.TestCase):
    def test_snapshot_replaces_previous_observations_for_sensor(self):
        store = TrackingStore()
        now = 1000.0
        first = make_observation(
            "office:epp_02:0", 1000, 1000, now, sensor="epp_02"
        )
        store.replace_sensor_observations("office", "epp_02", [first], now)
        self.assertEqual(len(store.get_state()["observations"]), 1)

        second = make_observation(
            "office:epp_02:1", 1100, 1000, now + 0.001, sensor="epp_02"
        )
        store.replace_sensor_observations("office", "epp_02", [second], now + 0.001)
        state = store.get_state()
        self.assertEqual(len(state["observations"]), 1)
        self.assertIn(second["id"], state["observations"])
        self.assertNotIn(first["id"], state["observations"])
        self.assertEqual(len(state["global_targets"]), 1)

    def test_observations_expire_on_tick(self):
        store = TrackingStore()
        now = 1000.0
        obs = make_observation("office:s1:1", 1000, 1000, now)
        store.replace_sensor_observations("office", "s1", [obs], now)
        changed = store.tick(now + 0.4)
        self.assertFalse(changed)
        self.assertEqual(len(store.get_state()["observations"]), 1)
        changed = store.tick(now + 0.51)
        self.assertTrue(changed)
        self.assertEqual(len(store.get_state()["observations"]), 0)
        # tracker target lingers until its 750ms TTL
        self.assertEqual(len(store.get_state()["global_targets"]), 1)
        store.tick(now + 0.76)
        self.assertEqual(len(store.get_state()["global_targets"]), 0)

    def test_store_filters_ghosts_and_invalid(self):
        store = TrackingStore()
        now = 1000.0
        near = make_observation("office:s1:1", 450, 2000, now)
        near["raw_x"], near["raw_y"] = 450, 2000
        far = make_observation("office:s1:2", 450, 3900, now)
        far["raw_x"], far["raw_y"] = 450, 3900
        invalid = make_observation("office:s1:3", 0, 0, now)
        invalid["valid"] = False
        store.replace_sensor_observations(
            "office", "s1", [near, far, invalid], now
        )
        observations = store.get_state()["observations"]
        self.assertEqual(list(observations), [near["id"]])

    def test_updated_at_only_changes_on_state_change(self):
        store = TrackingStore()
        now = 1000.0
        obs = make_observation("office:s1:1", 1000, 1000, now)
        store.replace_sensor_observations("office", "s1", [obs], now)
        first_updated = store.get_state()["updated_at"]
        self.assertFalse(store.tick(now + 0.1))
        self.assertEqual(store.get_state()["updated_at"], first_updated)
        self.assertTrue(store.tick(now + 0.6))
        self.assertNotEqual(store.get_state()["updated_at"], first_updated)

    def test_retain_sensors_removes_stale_room_sensor(self):
        store = TrackingStore()
        now = 1000.0
        obs = make_observation("office:s1:1", 1000, 1000, now)
        store.replace_sensor_observations("office", "s1", [obs], now)
        store.retain_sensors(set(), now)
        self.assertEqual(len(store.get_state()["observations"]), 0)

    def test_replace_sensor_snapshots_atomic_multi_sensor_and_retain(self):
        store = TrackingStore()
        now = 1000.0
        first = make_observation("office:s1:1", 1000, 1000, now, sensor="s1")
        second = make_observation("office:s2:1", 1000, 1000, now, sensor="s2")
        stale = make_observation("hall:s3:1", 1000, 1000, now, sensor="s3")
        store.replace_sensor_observations("hall", "s3", [stale], now)
        changed = store.replace_sensor_snapshots(
            [
                ("office", "s1", [first]),
                ("office", "s2", [second]),
            ],
            now,
            valid_sensor_keys={("office", "s1"), ("office", "s2")},
        )
        self.assertTrue(changed)
        state = store.get_state()
        self.assertEqual(
            sorted(state["observations"]),
            sorted([first["id"], second["id"]]),
        )
        self.assertEqual(len(state["global_targets"]), 1)
        # both distinct sensors contributed to one cluster's confidence
        self.assertEqual(
            next(iter(state["global_targets"].values()))["confidence"], 0.75
        )


if __name__ == "__main__":
    unittest.main()
