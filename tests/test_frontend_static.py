"""Static checks for frontend Private BLE UI safeguards (no build step)."""

import os
import re
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PANEL_JS = os.path.join(
    _ROOT, "custom_components", "prism", "frontend", "prism-panel.js"
)


class FrontendPrivateBleStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(_PANEL_JS, encoding="utf-8") as handle:
            cls.source = handle.read()

    def test_canonical_private_ble_helper_detects_keys(self):
        self.assertRegex(
            self.source,
            r"function isPrivateBleIdentityKey\(address\)\s*\{[\s\S]*?"
            r"PRIVATE_BLE:\[0-9A-F\]\{32\}",
        )

    def test_synthetic_assigned_private_ble_row_has_private_fields(self):
        start = self.source.index("if (!rowsByAddress.has(key))")
        end = self.source.index("rowsByAddress.set(key", start)
        segment = self.source[start : end + 400]
        self.assertIn("isPrivateBleIdentityKey(key)", segment)
        self.assertIn("identity_type: isPrivateAssigned ? \"private_ble_device\" : null", segment)
        self.assertIn("current_address: null", segment)

    def test_private_ble_render_detects_canonical_key_and_badge(self):
        self.assertIn(
            "isPrivateBleIdentityKey(device.address)", self.source
        )
        self.assertIn("Private BLE Device</span>", self.source)
        self.assertIn("Current address unavailable", self.source)

    def test_profile_card_uses_discovered_resolved_name(self):
        self.assertIn("discoveredByAddress.get(mainKey)", self.source)
        self.assertIn(
            "const discovered = discoveredByAddress.get(mainKey);", self.source
        )
        self.assertRegex(
            self.source,
            r"discovered\s*&&\s*discovered\.name",
        )

    def test_ble_event_updates_profile_card_summaries_in_place(self):
        start = self.source.index("_applyBleEvent(event) {")
        end = self.source.index("_scheduleBootstrapRefresh()", start)
        apply_event = self.source[start:end]
        self.assertIn("this._updateProfileCardSummaries();", apply_event)
        helper_start = self.source.index("_updateProfileCardSummaries() {")
        helper_end = self.source.index("_renderProfilesTab() {", helper_start)
        helper = self.source[helper_start:helper_end]
        self.assertIn("querySelectorAll(\"[data-profile-summary]\")", helper)
        self.assertIn("node.textContent = text", helper)
        self.assertNotIn("innerHTML", helper)
        self.assertIn(
            "data-profile-summary=\"${index}\"", self.source
        )


if __name__ == "__main__":
    unittest.main()
