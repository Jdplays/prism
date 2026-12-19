# AGENTS.md

PRISM is a HACS-compatible Home Assistant custom integration that fuses mmWave radar target entities with Bluetooth LE advertisements, deduplicates observations into persistent global targets, and labels them with people profiles in a native sidebar panel. The old standalone Go service, MQTT ingest, Docker setup, and static web app have been removed.

## Repository layout

- `custom_components/prism/__init__.py` — `async_setup_entry` / `async_unload_entry`; imports HA wiring lazily so the pure core can be tested without Home Assistant.
- `custom_components/prism/manifest.json` — integration manifest (`dependencies`: bluetooth, bluetooth_adapters, frontend, http, panel_custom, websocket_api; `after_dependencies`: mqtt; `iot_class`: local_push; version 0.1.0). `hacs.json`/README require Home Assistant **2026.10.0+** (for `bluetooth.async_register_advertisement_callback`).
- `custom_components/prism/config_flow.py` — single-instance UI config flow. Translations live in `strings.json` and `translations/en.json`.
- `custom_components/prism/const.py` — domain, storage key, panel/static paths, tick intervals.
- `custom_components/prism/hub.py` — HA runtime hub: storage load/save, radar state subscriptions, BLE stack subscriptions/scanner→area mapping, periodic tick/broadcasts, profile label injection, save operations.
- `custom_components/prism/websocket_api.py` — WS commands: `prism/get_bootstrap`, `prism/subscribe_state`, `prism/subscribe_ble`, `prism/save_rooms`, `prism/save_profiles`, `prism/save_settings`.
- `custom_components/prism/panel.py` — `StaticPathConfig` static path `/prism_static` and `panel_custom.async_register_panel` for url path `prism`, web component `prism-panel`.
- `custom_components/prism/frontend/prism-panel.js` — vanilla JS custom element + shadow DOM (no build step, no external imports). Map uses keyed SVG DOM nodes (no innerHTML) updated in place and coalesced via `requestAnimationFrame`; Settings has Rooms & Sensors / Profiles & BLE devices / General. Uses `hass.callWS` and `connection.subscribeMessage`, cleans up timers/subscriptions in `disconnectedCallback`, reconnects when `hass.connection` changes, and refreshes config on `config_revision` changes from other clients.
- `custom_components/prism/core/` — pure, HA-independent modules:
  - `geometry.py`, `transform.py`, `ghost.py`, `tracker.py`, `store.py`, `radar.py`, `ble_store.py`, `profiles.py`, `validation.py`, `timeutil.py`.
- `tests/` — stdlib `unittest` tests for pure core modules plus `test_hub_mock.py` mocked-HA regression tests (no Home Assistant installed required).
- `hacs.json`, `README.md`, `.github/workflows/tests.yml` — HACS metadata, docs, CI.

## Dev workflow and tests

Run from the repo root (no HA install needed):

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q custom_components tests
node --check custom_components/prism/frontend/prism-panel.js
```

- Keep pure core modules free of `homeassistant` imports; HA imports belong in `hub.py`, `panel.py`, `websocket_api.py`, `config_flow.py`, and lazily inside `__init__.py`.
- `custom_components/prism/core/__init__.py` is safe to import without HA. `custom_components/prism/__init__.py` only imports `.const` at top level.
- Frontend edits are picked up on HA restart/reload (static path served from `/prism_static`; no build step). If browser caching causes stale JS, bump a query string in `panel.py` or reload.

## Architecture and data flow

1. Configuration persists via `Store(hass, 1, "prism")` to `.storage/prism` JSON: `{rooms: {area_id: {name, polygon:[{x,y}], sensors:[{id,x,y,rotation_degrees,entity_prefix,target_count}]}}, profiles: [{id,name,color,devices:[{address,name,main}]}], settings: {...}}`. Single instance.
2. Room IDs are Home Assistant Area IDs. UI picks rooms from the HA area registry.
3. **Radar ingest**: hub subscribes to state changes for `sensor.<entity_prefix>_target_<N>_{x,y,distance}` for N=1..target_count (1..3) with `async_track_state_change_event`. Any change rebuilds that sensor's complete snapshot from current `hass.states` and calls the tracking store; stale sensor observations are removed when rooms/sensors change.
4. **BLE ingest**: hub requires HA 2026.10+'s `bluetooth.async_register_advertisement_callback(hass, callback, address)` (called first with bind-validated keyword args `callback=..., address=...`, then the real positional order; failures return `_NO_MATCH`). Discovery uses `bluetooth.async_register_callback(hass, cb, {"connectable": False}, BluetoothScanningMode.PASSIVE)` plus startup reconciliation via `async_discovered_service_info` when available. Per-address callbacks are retained across retention pruning (bounded LRU cap 512), due retries and a 30s known-device reconciliation run from the periodic tick (using cached service info / `async_last_service_info` / `async_discovered_service_info`), and per-address registration failures retry after 30s without disabling other addresses; aux retry/LRU/cache maps are pruned and bounded. missing global API logs an error, disables BLE, and reports `ble_available`/`ble_error` in bootstrap. Scanner `source` maps via typed registry maps (MAC/Bluetooth connection MACs, identifiers, device IDs, unambiguous config-entry IDs; collisions map to None) then validated `settings.scanner_area_overrides`; area IDs match room IDs for evidence.
5. **Tracking core** (`core/store.py`, `core/tracker.py`): snapshots are applied atomically for all sensors via `replace_sensor_snapshots` with one tracker update per refresh; snapshot replaces all observations for `(room, sensor)` after ghost filtering; valid observations expire after 500ms; targets cluster within 750mm/500ms, average position, room majority, greedy match to existing targets within 1000mm, `gt_<12 hex>` IDs via `secrets.token_hex(6)` never reused for active targets or the bounded 4096 recent-ID cache (older expired IDs use fresh 48-bit random tokens), TTL 750ms, confidence `0.5 + 0.25*(distinct (room,sensor) pairs -1)` capped 0.95, deterministic ordering.
6. **Profile labels** (`core/profiles.py`): applied by hub whenever state is built/broadcast; evidence from profile devices seen by scanner mapped to target room within 15s; score = main/secondary weight × RSSI factor × recency × optional radar/BLE distance proximity; greedy one-to-one assignment with confidence adjusted by share vs competing profiles; conservative min confidence 0.30; fields `profile_id`, `profile_name`, `profile_color`, `profile_confidence`, `profile_evidence` on each target. Tuning constants are at the top of `core/profiles.py` and documented in README.
7. **Periodic tick** (0.5s): refreshes every configured radar snapshot atomically from current `hass.states` before pruning (so unchanged/stationary sensor states do not flicker away, while unavailable/zero/invalid states still clear observations and expire targets), prunes expired radar observations/targets and BLE store, recomputes labels, and broadcasts state only when the **stable** content signature changes (excludes `last_seen`/`updated_at`, evidence ages/recency/score/RSSI, profile confidence decay; includes config revision, target/observation positions/membership, profile identity, evidence device identity/area). BLE device/scanner broadcasts are throttled to ~1s when dirty. Radar state_changed events still refresh that sensor immediately.
8. **WS/panel**: frontend bootstraps, subscribes to state and BLE events, and saves config. `connection.subscriptions[msg_id]` stores unsubscribe callbacks. Listener registries live in the shared `hass.data["prism"]["listeners"]` runtime dict so active subscriptions survive integration reload/recreate hub; stopped hubs refuse to publish. Save commands require `connection.user.is_admin` (return `unauthorized` otherwise) and serialize with `asyncio.Lock`; validation + storage snapshot persist happen before committing in-memory config, and successful saves bump shared `config_revision` included in state/bootstrap so other clients refresh. Panel registration is guarded so reload re-registers cleanly; WS commands registered once per HA runtime and resolve the hub dynamically from `hass.data["prism"]["hub"]`.

## HA API patterns / gotchas

- `StaticPathConfig` + `hass.http.async_register_static_paths([...])` (HA 2024.7+). Panel registration via `panel_custom.async_register_panel(...)`, removal via `frontend.async_remove_panel`; both wrapped to support sync/async return across HA versions.
- `hass.states.get(entity_id)` for radar values; `homeassistant.helpers.entity_registry` / `device_registry` / `area_registry` for candidates and scanner area mapping.
- `connection.send_result` before adding subscription listener and sending initial event; `connection.send_event(msg_id, payload)` for live updates.
- Unload must cancel radar unsubs, tick timer, Bluetooth discovery/global/per-address unsubs, clear drag/drag listeners, and remove the panel. Listener registries in the shared `hass.data["prism"]["listeners"]` runtime are intentionally **not** cleared on unload so existing WebSocket subscriptions survive reload; stopped hubs are guarded and cannot publish, and the reloaded hub broadcasts to those subscribers. Static path/WS command registration flags remain in `hass.data` so reload does not double-register.
- Save commands require admin (`connection.user.is_admin`); tests must set `connection.user` accordingly. Non-admin errors use code `unauthorized`. Storage failures propagate and leave `self.data`/BLE settings unchanged because persistence happens before commit under `self._save_lock`.
- Registry lookups (`get_areas`, `_scanner_lookup`) are cached for ~5s and invalidated on settings saves; tests that mutate fake registries after hub start should call `hub._invalidate_registry_caches()`.
- `core.transform.parse_target_xy`/`is_valid_target_values` centralize numeric target validation shared by transforms and radar status; unavailable/unknown/empty/invalid states never count as healthy.
- Tests must not import HA; use relative/direct imports of `custom_components.prism.core.*`.

## Data/model gotchas

- Coordinates are millimetres. Sensor `raw_x` is left/right, `raw_y` is forward; `rotation_degrees = 90` points forward toward +X. If radar `y` is missing/invalid, `distance` is used as `raw_y`. `unknown`/`unavailable`/`none`/`null`/empty, NaN/Inf, and both-zero targets are invalid.
- Observation IDs are `room:sensor:targetID`. Snapshot replacement removes gone IDs immediately. Ghost filter uses raw sensor-local X/Y (farther observation 1.6–2.4x range and <=12° bearing from a closer valid observation in the same snapshot).
- `find_containing_room` checks rooms in sorted room ID order for determinism.
- Room validation: >=3 finite polygon points, unique sensor IDs per room, non-empty `entity_prefix` normalized to lowercase slug, `target_count` integer 1..3. Profile validation: unique profile IDs, `#RRGGBB` color, device address belongs to at most one profile (uppercased), at most one `main` per profile (first wins).
- BLE store filtering: ignore RSSI below `ble_min_rssi`; snapshots hide devices with `seen_count < ble_min_seen` or best RSSI below threshold; retention prunes stale scanner sightings/devices. Settings can be changed live via WS save.
- MQTT output settings (`mqtt_output_enabled`, `mqtt_topic_prefix`) are a persisted stub only — do NOT add MQTT publishing unless requested; `mqtt` is in `after_dependencies` only.
- Frontend CSS follows HA theme variables inside shadow DOM (no hard-coded dark-only colors). Target label uses profile name/color when present, else `G-XXXX` from last 4 hex chars of target ID.
