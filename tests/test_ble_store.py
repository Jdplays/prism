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

    def test_private_ble_identity_rotates_current_address_on_single_record(self):
        store = BleDeviceStore(min_seen=2)
        canonical = "PRIVATE_BLE:00112233445566778899AABBCCDDEEFF"
        self.assertTrue(
            store.record(
                canonical,
                "Alice's Watch",
                -60,
                "s1",
                1000.0,
                current_address="AA:BB:CC:DD:EE:10",
                identity_type="private_ble_device",
            )
        )
        self.assertTrue(
            store.record(
                canonical,
                "Alice's Watch",
                -58,
                "s2",
                1001.0,
                current_address="AA:BB:CC:DD:EE:11",
                identity_type="private_ble_device",
            )
        )
        self.assertEqual(list(store.devices), [canonical])
        record = store.get_device(canonical)
        self.assertEqual(record["current_address"], "AA:BB:CC:DD:EE:11")
        self.assertEqual(record["identity_type"], "private_ble_device")
        self.assertEqual(record["seen_count"], 2)
        self.assertEqual(set(record["scanners"]), {"s1", "s2"})

        snapshot = store.snapshot(1001.0)
        self.assertEqual(len(snapshot), 1)
        self.assertEqual(snapshot[0]["address"], canonical)
        self.assertEqual(snapshot[0]["name"], "Alice's Watch")
        self.assertEqual(snapshot[0]["current_address"], "AA:BB:CC:DD:EE:11")
        self.assertEqual(snapshot[0]["identity_type"], "private_ble_device")

    def test_identity_fields_default_for_normal_devices(self):
        store = BleDeviceStore(min_seen=1)
        self.assertTrue(store.record("AA:BB:CC:DD:EE:01", "Dev", -60, "s1", 1.0))
        record = store.get_device("AA:BB:CC:DD:EE:01")
        self.assertEqual(record["current_address"], "AA:BB:CC:DD:EE:01")
        self.assertIsNone(record["identity_type"])
        snapshot = store.snapshot(1.0)[0]
        self.assertEqual(snapshot["current_address"], "AA:BB:CC:DD:EE:01")
        self.assertIn("identity_type", snapshot)
        self.assertIsNone(snapshot["identity_type"])

    def test_update_identity_updates_metadata_without_new_sighting(self):
        store = BleDeviceStore(min_seen=1)
        canonical = "PRIVATE_BLE:00112233445566778899AABBCCDDEEFF"
        store.record(
            canonical,
            "Old",
            -60,
            "s1",
            1000.0,
            current_address="AA:BB:CC:DD:EE:10",
            identity_type="private_ble_device",
        )
        self.assertFalse(
            store.update_identity(
                canonical,
                name="Old",
                current_address="AA:BB:CC:DD:EE:10",
                identity_type="private_ble_device",
            )
        )
        self.assertTrue(
            store.update_identity(
                canonical,
                name="New Name",
                current_address="aa:bb:cc:dd:ee:11",
                identity_type="private_ble_device",
            )
        )
        record = store.get_device(canonical)
        self.assertEqual(record["name"], "New Name")
        self.assertEqual(record["current_address"], "AA:BB:CC:DD:EE:11")
        self.assertEqual(record["seen_count"], 1)
        self.assertFalse(store.update_identity("UNKNOWN", name="x"))

    def test_migrate_device_rekeys_or_removes_raw_fallback(self):
        store = BleDeviceStore(min_seen=1)
        canonical = "PRIVATE_BLE:00112233445566778899AABBCCDDEEFF"
        store.record("AA:BB:CC:DD:EE:10", "Raw", -60, "s1", 1000.0)
        self.assertTrue(
            store.migrate_device(
                "AA:BB:CC:DD:EE:10",
                canonical,
                name="Watch",
                current_address="AABBCCDDEE10",
                identity_type="private_ble_device",
            )
        )
        self.assertIsNone(store.get_device("AA:BB:CC:DD:EE:10"))
        record = store.get_device(canonical)
        self.assertEqual(record["address"], canonical)
        self.assertEqual(record["name"], "Watch")
        self.assertEqual(record["current_address"], "AABBCCDDEE10")
        self.assertEqual(record["identity_type"], "private_ble_device")
        self.assertEqual(record["seen_count"], 1)

        # Existing canonical record has raw fallback merged into it; supplied
        # identity metadata is applied while counts combine.
        store.record("AA:BB:CC:DD:EE:11", "Raw2", -70, "s1", 1001.0)
        store.record(canonical, "Watch", -59, "s1", 1002.0)
        self.assertTrue(
            store.migrate_device(
                "AA:BB:CC:DD:EE:11",
                canonical,
                name="Other",
                current_address="AABBCCDDEE11",
                identity_type="private_ble_device",
            )
        )
        self.assertIsNone(store.get_device("AA:BB:CC:DD:EE:11"))
        record = store.get_device(canonical)
        self.assertEqual(record["name"], "Other")
        self.assertEqual(record["current_address"], "AABBCCDDEE11")
        self.assertEqual(record["seen_count"], 3)
        self.assertTrue(store.remove_device(canonical))
        self.assertFalse(store.remove_device(canonical))

    def test_migrate_device_merges_raw_sightings_into_canonical(self):
        store = BleDeviceStore(min_seen=1)
        canonical = "PRIVATE_BLE:00112233445566778899AABBCCDDEEFF"
        store.record(
            canonical,
            "Watch",
            -70,
            "s1",
            1000.0,
            current_address="AABBCCDDEE10",
            identity_type="private_ble_device",
        )
        store.record("AA:BB:CC:DD:EE:11", "Raw", -60, "s1", 1010.0)
        store.record("AA:BB:CC:DD:EE:11", "Raw", -55, "s2", 1020.0)
        self.assertTrue(
            store.migrate_device(
                "AA:BB:CC:DD:EE:11",
                canonical,
                name="Watch",
                current_address="AABBCCDDEE11",
                identity_type="private_ble_device",
            )
        )
        self.assertIsNone(store.get_device("AA:BB:CC:DD:EE:11"))
        record = store.get_device(canonical)
        self.assertEqual(record["name"], "Watch")
        self.assertEqual(record["first_seen_ts"], 1000.0)
        self.assertEqual(record["last_seen_ts"], 1020.0)
        self.assertEqual(record["rssi"], -55.0)
        self.assertEqual(record["best_rssi"], -55.0)
        self.assertEqual(record["seen_count"], 3)
        self.assertEqual(record["current_address"], "AABBCCDDEE11")
        self.assertEqual(record["identity_type"], "private_ble_device")
        self.assertEqual(record["scanners"]["s1"]["seen_count"], 2)
        self.assertEqual(record["scanners"]["s1"]["best_rssi"], -60.0)
        self.assertEqual(record["scanners"]["s1"]["last_seen_ts"], 1010.0)
        self.assertEqual(record["scanners"]["s2"]["seen_count"], 1)
        self.assertEqual(record["scanners"]["s2"]["rssi"], -55.0)

        # Canonical-only sightings stay intact when no raw fallback exists.
        self.assertFalse(
            store.migrate_device("AA:BB:CC:DD:EE:99", canonical)
        )
        self.assertEqual(store.get_device(canonical)["seen_count"], 3)


if __name__ == "__main__":
    unittest.main()
