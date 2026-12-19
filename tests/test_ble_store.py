import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from custom_components.prism.core.ble_store import BleDeviceStore  # noqa: E402


class BleDeviceStoreTests(unittest.TestCase):
    def test_record_tracks_best_current_rssi_and_scanner_sightings(self):
        store = BleDeviceStore(min_rssi=-90, retention_seconds=300, min_seen=2)
        self.assertTrue(
            store.record("aa:bb:cc:dd:ee:ff", "Phone", -70, "scanner1", 1000.0)
        )
        self.assertTrue(
            store.record("AA:BB:CC:DD:EE:FF", "Phone 2", -60, "scanner1", 1001.0)
        )
        self.assertTrue(
            store.record("AA:BB:CC:DD:EE:FF", None, -80, "scanner2", 1002.0)
        )

        record = store.get_device("aa:bb:cc:dd:ee:ff")
        self.assertIsNotNone(record)
        self.assertEqual(record["name"], "Phone 2")
        self.assertEqual(record["rssi"], -80.0)
        self.assertEqual(record["best_rssi"], -60.0)
        self.assertEqual(record["seen_count"], 3)
        self.assertEqual(record["scanners"]["scanner1"]["seen_count"], 2)
        self.assertEqual(record["scanners"]["scanner1"]["best_rssi"], -60.0)
        self.assertEqual(record["scanners"]["scanner2"]["rssi"], -80.0)

        snapshot = store.snapshot(1002.0)
        self.assertEqual(len(snapshot), 1)
        self.assertEqual(snapshot[0]["address"], "AA:BB:CC:DD:EE:FF")
        self.assertEqual(snapshot[0]["seen_count"], 3)
        self.assertIn("last_seen", snapshot[0]["scanners"]["scanner1"])

    def test_min_rssi_filters_ingest(self):
        store = BleDeviceStore(min_rssi=-80)
        self.assertFalse(store.record("AA:BB:CC:DD:EE:01", "Weak", -85, "s1", 1.0))
        self.assertTrue(store.record("AA:BB:CC:DD:EE:02", "Ok", -80, "s1", 1.0))
        self.assertIsNone(store.get_device("AA:BB:CC:DD:EE:01"))

    def test_min_seen_hides_devices_until_threshold(self):
        store = BleDeviceStore(min_seen=2)
        store.record("AA:BB:CC:DD:EE:01", "Dev", -60, "s1", 1.0)
        self.assertEqual(store.snapshot(1.0), [])
        store.record("AA:BB:CC:DD:EE:01", "Dev", -60, "s1", 2.0)
        self.assertEqual(len(store.snapshot(2.0)), 1)

    def test_retention_prunes_scanners_and_devices(self):
        store = BleDeviceStore(retention_seconds=300)
        store.record("AA:BB:CC:DD:EE:01", "Dev", -60, "s1", 1000.0)
        store.record("AA:BB:CC:DD:EE:01", "Dev", -60, "s2", 1000.0)
        store.record("AA:BB:CC:DD:EE:02", "Dev2", -60, "s1", 1000.0)

        # scanner s2 stale for first device, s1 still recent
        store.record("AA:BB:CC:DD:EE:01", "Dev", -60, "s1", 1250.0)
        removed = store.prune(1301.0)
        self.assertEqual(removed, {"AA:BB:CC:DD:EE:02"})
        record = store.get_device("AA:BB:CC:DD:EE:01")
        self.assertNotIn("s2", record["scanners"])
        self.assertIn("s1", record["scanners"])

        removed = store.prune(1600.0)
        self.assertEqual(removed, {"AA:BB:CC:DD:EE:01"})
        self.assertEqual(store.snapshot(1600.0), [])

    def test_update_settings_changes_filtering(self):
        store = BleDeviceStore(min_rssi=-90, retention_seconds=300, min_seen=2)
        for index in range(2):
            store.record(
                "AA:BB:CC:DD:EE:01", "Dev", -70, "s1", 1000.0 + index
            )
        self.assertEqual(len(store.snapshot(1002.0)), 1)
        store.update_settings(min_seen=3)
        self.assertEqual(store.snapshot(1002.0), [])
        store.update_settings(min_seen=2)
        store.record("AA:BB:CC:DD:EE:01", "Dev", -70, "s1", 1003.0)
        self.assertEqual(len(store.snapshot(1003.0)), 1)
        store.update_settings(min_seen=1)
        self.assertEqual(len(store.snapshot(1003.0)), 1)
        store.update_settings(min_rssi=-60)
        self.assertEqual(store.snapshot(1003.0), [])

    def test_scanner_sources(self):
        store = BleDeviceStore()
        store.record("AA:BB:CC:DD:EE:01", "Dev", -60, "s1", 1.0)
        store.record("AA:BB:CC:DD:EE:02", "Dev", -60, "s2", 1.0)
        self.assertEqual(store.scanner_sources(), ["s1", "s2"])


if __name__ == "__main__":
    unittest.main()
