# PRISM

PRISM is a Home Assistant custom integration for room-level presence tracking. It combines mmWave radar target entities (for example Everything Presence Pro sensors) with Bluetooth Low Energy advertisements from Home Assistant's Bluetooth stack (for example an ESPHome Bluetooth proxy), deduplicates observations into persistent global targets, and labels targets with people profiles based on their BLE devices.

Everything runs inside Home Assistant: no standalone service, MQTT ingest, or Docker container is required. Configuration and visualization live in a native **PRISM** sidebar panel.

## Installation (HACS)

1. In HACS, open **Integrations** → the three-dot menu → **Custom repositories**.
2. Add `https://github.com/Jdplays/prism` as an **Integration** repository.
3. Install **PRISM** and restart Home Assistant.
4. Go to **Settings → Devices & Services → Add Integration**, search for **PRISM**, and confirm the single-instance setup.
5. Open **PRISM** in the Home Assistant sidebar.

The integration has no external Python requirements and uses Home Assistant APIs (`bluetooth`, `bluetooth_adapters`, `frontend`, `http`, `panel_custom`, `websocket_api`; optional `after_dependencies: mqtt`). **Requires Home Assistant 2026.10 or newer** — PRISM uses `bluetooth.async_register_advertisement_callback` (per-address every-advertisement callbacks) and reports a clear error/disabled BLE status if that API is unavailable.

Configuration changes (saving rooms, profiles, or settings) require a Home Assistant **admin** user; non-admin users receive an `unauthorized` error from the WebSocket API. Viewing the panel (including discovered BLE device metadata/RSSI) is available to any signed-in HA user with access to the panel.

## Panel overview

The panel has two tabs:

- **Map** — live SVG floor plan showing room polygons, radar sensors (with a 650 mm facing line), raw observations, and global targets. Targets show the matched profile name/color when labelled, otherwise a short ID like `G-ABCD`. Hover a target for full details/evidence. A collapsible raw JSON debug view is included.
- **Settings** — three sections:
  - **Rooms & Sensors** — pick HA Areas as rooms, draw polygon corners by clicking the mm canvas, drag points/sensors, and configure radar sensors (`id`, `entity_prefix`, `target_count` 1–3, `rotation_degrees`, `x`, `y`). Radar prefixes are auto-detected from entities matching `sensor.<prefix>_target_<N>_x`; each sensor shows whether its expected radar entities exist.
  - **Profiles & BLE devices** — create/rename/delete profiles with a color, view live discovered BLE devices (address, name, scanner Areas, RSSI, seen count, last seen), assign each device to at most one profile, and choose one main device per profile. Private BLE Devices resolved through Home Assistant show one stable row with their friendly name and rotating current address. Scanner → HA Area mapping status and scanner overrides are shown here/general settings.
  - **General** — BLE filtering (min RSSI, retention seconds, min seen count), advanced scanner-to-area override JSON map (also editable per scanner in Profiles), and stub MQTT output settings.

## Data collection

### Radar

For a sensor with `entity_prefix = epp_office` and `target_count = 3`, PRISM listens to Home Assistant state changes for:

- `sensor.epp_office_target_1_x`, `_y`, `_distance` … up to target 3.

Each change rebuilds that sensor's complete snapshot from current `hass.states` and feeds the tracking store. `y` falls back to `distance` if missing/invalid. Values such as `unknown`, `unavailable`, `none`, `null`, or empty are rejected, as are both-zero targets. Sensor-local coordinates are converted to room coordinates using the sensor position and rotation. Observations are filtered for multipath ghosts (a farther target at 1.6–2.4× range and within 12° of a closer target from the same snapshot) before storage. A snapshot replaces all observations from that room/sensor, so disappearing target IDs vanish immediately.

### BLE

PRISM requires Home Assistant 2026.10+ and subscribes to Home Assistant's Bluetooth stack (`async_register_callback` with matcher `{"connectable": false}` in `PASSIVE` scanning mode). It calls `bluetooth.async_register_advertisement_callback(hass, callback, address)` for each discovered address so every advertisement is received. Per-address callbacks are retained across retention pruning (bounded by a 512-entry LRU cap, with startup reconciliation of known scanner devices), and a per-address registration failure is retried without disabling other addresses (due retries are attempted during the periodic tick, plus a 30-second known-device reconciliation when HA exposes `async_discovered_service_info`). If the required 2026.10+ advertisement callback API is missing, PRISM logs a clear error and disables BLE features rather than silently falling back to changed-ads-only behavior. Advertisement `source` values are mapped to HA Areas automatically using HA's `bluetooth` config entries (`entry.unique_id` / `entry.data["source"]` -> `source_device_id` device-registry area, falling back to an unambiguous `source_config_entry_id` device area) before falling back to typed HA device registry connections (MAC/Bluetooth), identifiers, device IDs, and unambiguous shared config-entry IDs. This handles ESPHome Bluetooth proxies whose BLE scanner MAC differs from their Wi-Fi/network MAC. MAC normalization accepts only standard MAC forms (a trimmed bare 12-hex address or six 2-hex groups with consistent `:`/`-` separators, case-insensitive); non-MAC source names live in a separate normalized name namespace so arbitrary strings containing 12 hex characters cannot alias MAC keys, and malformed Bluetooth scanner entries whose properties raise are skipped defensively. Ambiguous/missing mappings stay unmapped for an explicit `scanner_area_overrides` map in the UI (validated against HA Areas on save, highest priority; MAC override keys match MAC variants but not non-MAC source names), and lookups are cached ~5s and invalidated on settings saves. For unusual scanner setups, check the scanner -> HA Area mapping shown in Settings and add an override if needed.

Devices are stored in memory with address, name, current/best RSSI, per-scanner sightings, first/last seen, and seen count. Default BLE filters:

- `ble_min_rssi = -90` dBm (weaker advertisements are ignored)
- `ble_retention_seconds = 300`
- `ble_min_seen = 2`

Stale scanner sightings/devices are pruned periodically. Per-address advertisement subscriptions are retained across retention pruning (bounded by a 512-entry LRU cap, with auxiliary retry/LRU maps pruned and bounded) so stationary/returning devices keep updating, and all callbacks are removed on unload.

#### Private BLE Devices (rotating addresses)

Apple Watch/iPhone and similar devices rotate resolvable private BLE addresses, so raw advertisement addresses change every ~15 minutes. PRISM automatically consumes Home Assistant's core **`private_ble_device`** integration when configured:

- It discovers `private_ble_device` config entries (`entry.data["irk"]`) dynamically and uses a stable canonical key `PRIVATE_BLE:<IRK_HEX>`. Mapping refreshes are cached at most every ~5s on the periodic tick, with separate ~1s-throttled on-demand forced refreshes for unmapped advertisements.
- It locates the entry's HA `device_tracker` entity through the entity/device registries and reads its `current_address` attribute (normalized to 12 uppercase hex characters). When the device is unavailable or has no `current_address`, no address mapping exists until it is visible again.
- Advertisements from any current address of that device are stored under the canonical key with the friendly name (HA device `name_by_user`, then non-generic entry/device name, then `Private BLE <IRK[:6]>`) and the latest raw address in `current_address`.
- The profile list shows the friendly name, a **Private BLE Device** badge, and the current raw address, while profile assignments store the canonical key so the assignment persists across address rotation and radar target labels keep working.

To get a clean label, rename the device (or config entry) in Home Assistant under Settings → Devices & Services → Private BLE Device. New entries/renames/removed entries are picked up without reloading PRISM. Non-private BLE devices keep using their advertised address as before.

**Existing raw-MAC profile assignments do not auto-migrate.** If a watch/phone was previously assigned to a profile by its old raw advertised address before Private BLE Device was configured, PRISM keeps that old raw address entry (which will stop seeing advertisements once the address rotates). After enabling Private BLE Device, open **Profiles & BLE devices**, remove/ignore the old raw-address row, and assign the person's profile to the resolved **Private BLE Device** row once; that canonical assignment then persists across address rotations. PRISM also removes duplicate raw-address fallback rows automatically once the canonical identity resolves. Profile cards display the latest resolved HA device name when the Private BLE device is discovered, even if the stored profile name snapshot is older.

## Tracking core

The pure Python core lives in `custom_components/prism/core/` and has no Home Assistant imports:

- **Geometry**: ray-casting point-in-polygon, deterministic containing-room lookup (sorted room/area IDs), sensor-local to global transform using `rotation_degrees`.
- **Observations**: IDs `room:sensor:targetID`, TTL 500 ms, ghost filter before storage.
- **TargetTracker**: clusters valid observations within 750 mm and 500 ms (same-sensor duplicates allowed), averages position, chooses room majority, greedily matches clusters to existing persistent targets within 1000 mm, and creates `gt_<12 hex>` IDs via `secrets.token_hex(6)` that are never reused for active targets or the bounded cache of 4096 recently issued IDs (older expired IDs rely on fresh 48-bit random tokens). Confidence is `0.5 + 0.25 * (distinct (room, sensor) pairs - 1)` capped at `0.95`. Targets expire after 750 ms without observations.
- **Persistence**: `homeassistant.helpers.storage.Store` at `.storage/prism` with `rooms`, `profiles`, and `settings`. Rooms are keyed by HA Area ID; profiles store devices as `{address, name, main}`.

### Profile labelling

Each global target gets `profile_id`, `profile_name`, `profile_color`, `profile_confidence`, and `profile_evidence` debug info. Evidence comes from profile devices seen by a scanner mapped to the target's room within the last 15 seconds. The score combines:

- device weight: `1.0` main device, `0.6` secondary device
- RSSI factor: normalized between -105 dBm (0.15) and -50 dBm (1.0)
- recency: linear decay from 1.0 at 0 s to 0.4 at the 15 s window edge
- optional distance proximity: compares BLE RSSI-estimated distance (TX power -59 dBm, path-loss exponent 2.0) with radar target distance to the nearest room sensor using a smooth floored log-distance factor (`0.75–1.0`, log scale `0.9`) with no hard cutoff, so a sole valid candidate at strong or typical weak RSSI still labels. When multiple targets of the same profile share a room, candidates whose log-distance error exceeds the best-matching target's are smoothly penalized relative to that competitor down to a floor of `0.65` (log scale `0.75`); a sole candidate keeps a relative factor of `1.0`. Missing radar/room sensor distance leaves the factor at `1.0`. This suppresses wrong/distant targets without dropping valid single-target labels.

**Profile continuity/hysteresis:** `label_targets` accepts an optional pure `previous_assignments` memory map (`profile_id -> {target_id, x, y, in_room, anchor_ts, last_assigned_ts/updated_ts}`); the hub owns `_profile_memory` (reset on stop/reload, pruned for deleted/changed profiles and expired entries). Continuity is a bounded tie-breaker (up to `1.4×` ranking multiplier) applied only after a candidate's raw evidence clears the `0.30` minimum; it can never rescue sub-threshold raw evidence or a clearly better raw winner. Its time decay is measured from `anchor_ts` (legacy entries fall back to `last_assigned_ts`/`updated_ts`), which is refreshed only when the assignment changes or the pair wins on raw evidence without continuity (`profile_evidence["raw_supported"]`)—merely keeping a previous label alive does not refresh the anchor. Spatial behavior: full strength within `500 mm` of the previous position, decaying linearly to zero at `2000 mm` movement, with time decay to zero over an `8 s` grace window from the anchor. If the previous target ID disappears briefly, a new target ID near the previous position/room (within `1200 mm`, same room) can inherit the prior during that grace window; while the previous target still exists it owns the prior, and far/teleported targets or expired grace get no bonus. Thus a stationary raw-supported target keeps continuity, while a stale/wrong initial label ages out and a legitimate switch occurs. Debug `profile_evidence.continuity` records match type, distance moved, age, spatial/time factors, and multiplier; `profile_evidence` also records `raw_profile_score`, `profile_rank_score`, `raw_supported`, and per-device distance/relative factors.

To keep multi-target rooms distinct, profiles are assigned to targets one-to-one greedily by confidence. Candidate ranking uses unclamped raw/rank scores internally (no pre-comparison saturation) and confidence is adjusted by the profile's share of evidence among competing profiles for that target (`score * (0.5 + 0.5 * share)`), capped at `1.0` for display. Raw candidates below the conservative minimum confidence of `0.30` are excluded before continuity; final labels still require confidence `>= 0.30`. Tuning constants are documented at the top of `core/profiles.py`.

## Live updates / WebSocket API

The panel uses `hass.callWS` for:

- `prism/get_bootstrap` — rooms, profiles, settings, HA Areas, radar candidates/status, scanners, current state, BLE devices
- `prism/subscribe_state` — subscription with initial state then updates (labels included)
- `prism/subscribe_ble` — subscription with initial BLE devices/scanners then updates (~1 s throttle when changed)
- `prism/save_rooms`, `prism/save_profiles`, `prism/save_settings` — validated saves

A 500 ms timer atomically refreshes configured radar snapshots from current `hass.states` in a single store/tracker update (keeping stationary targets alive without new state changes, and clearing them when states are unavailable/invalid/zero), prunes expired radar observations/targets and BLE sightings, recomputes profile labels, and broadcasts state only when stable content changed (volatile timestamps, evidence ages/scores, RSSI, and decaying confidence are excluded from the broadcast signature). Radar `state_changed` events still refresh a sensor immediately and publish. Configuration saves are serialized with an `asyncio.Lock`, validated and persisted before committing in-memory state, increment a shared `config_revision`, and notify other open panels to refresh bootstrap config. The map uses keyed SVG DOM nodes updated in place (coalesced with `requestAnimationFrame`) so hover tooltips and views are preserved without full SVG rebuilds.

## Limitations

- **BLE private addresses**: devices with rotating resolvable private addresses are supported through Home Assistant's Private BLE Device integration (IRK-based identity resolution as described above). PRISM relies on HA's `device_tracker` entity attributes (`current_address`): an initially unresolved advertisement from a new address may appear as a raw row until the tracker is visible with a valid current address; previously resolved raw addresses and fallback rows are reconciled against bounded per-identity known-address history whenever mapping refreshes. Non-private devices still match by advertised address only.
- **MQTT output is a stub**: `mqtt_output_enabled` and `mqtt_topic_prefix` are persisted/editable but no MQTT messages are published in v1.
- **HA version**: requires Home Assistant 2026.10+ for the Bluetooth per-address advertisement callback API.
- **Authorization**: saving rooms/profiles/settings requires an HA admin user; viewing the panel shows discovered BLE device data to HA users with panel access.
- **Calibration bounds**: coordinates are limited to ±1,000,000 mm, rotation to ±3600°, polygon to 1000 points, sensors to 50 per room, and names/prefixes/addresses have bounded lengths.
- **Panel only**: v1 does not expose HA entities, events, or services.
- **Map viewport**: auto-fits rooms, configured sensors, and current valid observations/targets using snapped bounds with a margin; no interactive zoom.
- **Bluetooth dependency**: BLE discovery relies on Home Assistant's Bluetooth integration being configured and receiving advertisements through adapters or ESPHome Bluetooth proxies. Scanner-to-Area mapping is automatic when HA's Bluetooth config entry exposes `source_device_id` / `source_config_entry_id` metadata; unusual proxies or missing/ambiguous metadata may remain unmapped until you set an explicit `scanner_area_overrides` entry in Settings.

## Development / tests

Run the pure-Python tests and syntax checks locally (Home Assistant is not required for tests):

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q custom_components tests
node --check custom_components/prism/frontend/prism-panel.js
```

The frontend is a single vanilla JS web component with a shadow DOM (no build step, no external imports). See `AGENTS.md` for architecture notes.

## License

PRISM is licensed under the [MIT License](LICENSE).
