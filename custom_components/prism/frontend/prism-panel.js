const MAP_WIDTH = 960;
const MAP_HEIGHT = 640;
const CALIB_WIDTH = 960;
const CALIB_HEIGHT = 640;
const PADDING = 48;
const SENSOR_FACING_LENGTH_MM = 650;
const DEFAULT_BOUNDS = { minX: 0, minY: 0, maxX: 4000, maxY: 4000 };
const MAX_COORDINATE_MM = 1000000;
const MAX_ROTATION_DEGREES = 3600;
const MAX_ROOM_NAME_LENGTH = 200;
const MAX_SENSOR_ID_LENGTH = 100;
const MAX_ENTITY_PREFIX_LENGTH = 150;
const MAX_PROFILE_NAME_LENGTH = 100;
const MAX_DEVICE_NAME_LENGTH = 200;
const MAX_TOPIC_PREFIX_LENGTH = 200;
const MAX_POLYGON_POINTS = 1000;
const MAX_SENSORS_PER_ROOM = 50;
const SVG_NS = "http://www.w3.org/2000/svg";
const PROFILE_PALETTE = [
  "#2ec4b6",
  "#e76f51",
  "#ffb703",
  "#8ecae6",
  "#b388eb",
  "#90be6d",
  "#f28482",
  "#4d908e",
];

const STYLES = `
:host {
  display: block;
  min-height: 100%;
  color: var(--primary-text-color, #212121);
  background: var(--primary-background-color, var(--lovelace-background, #fafafa));
  font-family: var(--paper-font-body1_-_font-family, Roboto, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif);
  font-size: 14px;
}
* { box-sizing: border-box; }
.app { padding: 16px; max-width: 1680px; margin: 0 auto; }
.topbar {
  display: flex; align-items: center; gap: 16px; flex-wrap: wrap;
  margin-bottom: 12px;
}
.brand { font-size: 22px; font-weight: 700; letter-spacing: .04em; }
.tabs, .subtabs { display: flex; gap: 6px; flex-wrap: wrap; }
button, select, input, textarea { font: inherit; }
button {
  cursor: pointer; border-radius: 6px;
  border: 1px solid var(--divider-color, #d0d0d0);
  background: var(--card-background-color, #fff);
  color: var(--primary-text-color, #212121);
  padding: 7px 12px;
}
button:hover { border-color: var(--primary-color, #03a9f4); }
button.primary {
  background: var(--primary-color, #03a9f4);
  border-color: var(--primary-color, #03a9f4);
  color: var(--text-primary-color, #fff);
  font-weight: 600;
}
button.danger { color: var(--error-color, #c62828); border-color: var(--error-color, #c62828); }
button:disabled { opacity: .48; cursor: not-allowed; }
.tab-btn { border-radius: 6px 6px 0 0; border-bottom: 2px solid transparent; background: transparent; padding: 8px 14px; font-weight: 600; }
.tab-btn.active { border-bottom-color: var(--primary-color, #03a9f4); color: var(--primary-color, #03a9f4); }
.subtab-btn { background: transparent; }
.subtab-btn.active { background: var(--primary-color, #03a9f4); border-color: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); }
.banner {
  margin-bottom: 10px; padding: 10px 12px; border-radius: 6px;
  background: var(--warning-color, #ff9800); color: #1b1b1b; font-weight: 600;
}
.hidden { display: none !important; }
.view { display: block; }
.settings-subtabs { margin-bottom: 12px; }
.card {
  background: var(--card-background-color, #fff);
  border: 1px solid var(--divider-color, #e0e0e0);
  border-radius: 10px;
  padding: 14px;
}
h3, h4 { margin: 0 0 10px; }
p.hint, .hint { color: var(--secondary-text-color, #727272); font-size: 12.5px; line-height: 1.45; margin: 6px 0; }
.row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.row.between { justify-content: space-between; }
.grow { flex: 1 1 180px; min-width: 0; }
label.field { display: flex; flex-direction: column; gap: 4px; font-size: 12.5px; color: var(--secondary-text-color, #555); }
label.inline { flex-direction: row; align-items: center; gap: 8px; color: var(--primary-text-color, #212121); }
input[type="text"], input[type="number"], input[type="search"], select, textarea {
  width: 100%;
  border-radius: 6px;
  border: 1px solid var(--divider-color, #c7c7c7);
  background: var(--card-background-color, #fff);
  color: var(--primary-text-color, #212121);
  padding: 7px 8px;
  min-height: 34px;
}
input[type="color"] { width: 44px; height: 34px; padding: 2px; border-radius: 6px; border: 1px solid var(--divider-color, #c7c7c7); background: var(--card-background-color, #fff); }
textarea { min-height: 110px; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; }
input:focus, select:focus, textarea:focus { outline: 2px solid var(--primary-color, #03a9f4); outline-offset: 1px; }
.map-toolbar { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }
.status { color: var(--secondary-text-color, #666); font-size: 13px; }
.map-wrap {
  border: 1px solid var(--divider-color, #e0e0e0);
  border-radius: 10px;
  overflow: hidden;
  background: var(--secondary-background-color, #f5f5f5);
}
.map-svg { display: block; width: 100%; height: auto; aspect-ratio: 960 / 640; background: var(--secondary-background-color, #f5f5f5); }
.room-shape { fill: var(--secondary-background-color, rgba(127,127,127,.12)); stroke: var(--secondary-text-color, #6f858f); stroke-width: 2; }
.room-label { fill: var(--primary-text-color, #333); font-size: 14px; font-weight: 700; pointer-events: none; }
.sensor-facing { stroke: #e76f51; stroke-width: 3; stroke-linecap: round; }
.sensor-dot { fill: #e76f51; stroke: var(--card-background-color, #fff); stroke-width: 2; }
.sensor-label { fill: #e76f51; font-size: 12px; font-weight: 700; pointer-events: none; paint-order: stroke; stroke: var(--card-background-color, #fff); stroke-width: 3; }
.observation circle { fill: #83c5be; opacity: .45; }
.observation-outside circle { fill: #ffb703; opacity: .58; }
.target-halo { fill: rgba(46,196,182,.18); stroke: #2ec4b6; stroke-width: 2; }
.target-dot { fill: #2ec4b6; stroke: #eafffc; stroke-width: 2; }
.target-outside .target-halo { fill: rgba(255,183,3,.16); stroke: #ffb703; }
.target-outside .target-dot { fill: #ffb703; stroke: #fff7df; }
.target.labelled .target-halo { fill: var(--target-color, #2ec4b6); fill-opacity: .20; stroke: var(--target-color, #2ec4b6); }
.target.labelled .target-dot { fill: var(--target-color, #2ec4b6); stroke: var(--card-background-color, #fff); }
.target-label { fill: var(--primary-text-color, #222); font-size: 14px; font-weight: 800; paint-order: stroke; pointer-events: none; stroke: var(--card-background-color, #fff); stroke-width: 4; stroke-linejoin: round; }
.target.labelled .target-label { fill: var(--target-color, var(--primary-text-color, #222)); }
details.debug { margin-top: 12px; }
details.debug summary { cursor: pointer; color: var(--secondary-text-color, #666); font-weight: 600; }
pre.debug-pre {
  max-height: 420px; overflow: auto; padding: 12px; border-radius: 8px;
  border: 1px solid var(--divider-color, #e0e0e0);
  background: var(--card-background-color, #fff);
  color: var(--primary-text-color, #212121);
  font: 12px/1.45 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
.pane-grid { display: grid; grid-template-columns: minmax(220px, 300px) minmax(0, 1fr); gap: 12px; align-items: start; }
.pane-grid.wide-left { grid-template-columns: minmax(280px, 380px) minmax(0, 1fr); }
.stack { display: flex; flex-direction: column; gap: 12px; }
.room-list, .profile-list { display: flex; flex-direction: column; gap: 6px; margin-top: 10px; }
.room-btn, .profile-item { width: 100%; text-align: left; display: flex; justify-content: space-between; gap: 8px; align-items: center; }
.room-btn.active { border-color: var(--primary-color, #03a9f4); box-shadow: inset 3px 0 0 var(--primary-color, #03a9f4); font-weight: 600; }
.calib-layout { display: grid; grid-template-columns: minmax(0, 1fr) minmax(240px, 330px); gap: 12px; align-items: start; }
.calib-canvas {
  border: 1px solid var(--divider-color, #e0e0e0);
  border-radius: 8px; overflow: hidden; background: var(--secondary-background-color, #f5f5f5);
  touch-action: none;
}
.calib-svg { display: block; width: 100%; height: auto; aspect-ratio: 960 / 640; user-select: none; touch-action: none; }
.calib-bg { fill: var(--secondary-background-color, #f5f5f5); cursor: crosshair; }
.calib-grid { pointer-events: none; }
.calib-grid line { stroke: var(--divider-color, #d9d9d9); stroke-width: 1; opacity: .65; pointer-events: none; }
.calib-grid text { fill: var(--secondary-text-color, #777); font-size: 10px; pointer-events: none; }
.calib-poly { fill: rgba(3,169,244,.10); stroke: var(--primary-color, #03a9f4); stroke-width: 2.5; pointer-events: none; }
.calib-polyline { fill: none; stroke: var(--primary-color, #03a9f4); stroke-width: 2; stroke-dasharray: 6 4; pointer-events: none; }
.calib-point { fill: var(--primary-color, #03a9f4); stroke: var(--card-background-color, #fff); stroke-width: 2; cursor: grab; }
.calib-point:active { cursor: grabbing; }
.calib-sensor line { stroke: #e76f51; stroke-width: 3; stroke-linecap: round; pointer-events: stroke; cursor: grab; }
.calib-sensor circle { fill: #e76f51; stroke: var(--card-background-color, #fff); stroke-width: 2; cursor: grab; pointer-events: all; }
.calib-sensor.active circle { stroke: var(--primary-color, #03a9f4); stroke-width: 4; }
.calib-sensor text { fill: #e76f51; font-size: 12px; font-weight: 700; pointer-events: all; cursor: grab; paint-order: stroke; stroke: var(--card-background-color, #fff); stroke-width: 3; }
.vertex-row { display: grid; grid-template-columns: 36px minmax(0, 1fr) minmax(0, 1fr) auto; gap: 6px; align-items: center; margin-bottom: 6px; }
.vertex-row input { min-height: 30px; padding: 4px 6px; }
.sensor-list { display: flex; flex-direction: column; gap: 8px; }
.sensor-card { border: 1px solid var(--divider-color, #e0e0e0); border-radius: 8px; padding: 10px; }
.sensor-card.selected { border-color: var(--primary-color, #03a9f4); box-shadow: 0 0 0 1px var(--primary-color, #03a9f4); }
.sensor-card-head { display: flex; justify-content: space-between; align-items: center; gap: 6px; margin-bottom: 8px; cursor: pointer; font-weight: 600; }
.detect { font-size: 12px; margin-top: 6px; color: var(--secondary-text-color, #727272); }
.detect.ok { color: var(--success-color, var(--primary-color, #2e7d32)); }
.detect.partial { color: var(--warning-color, #ef6c00); }
.detect.invalid { color: var(--error-color, #c62828); }
.detect.none { color: var(--error-color, #c62828); }
.candidate { border: 1px solid var(--divider-color, #e0e0e0); border-radius: 8px; padding: 8px 10px; margin-top: 6px; display: flex; justify-content: space-between; gap: 8px; align-items: center; flex-wrap: wrap; }
.ble-device { border: 1px solid var(--divider-color, #e0e0e0); border-radius: 8px; padding: 9px 10px; margin-bottom: 8px; display: grid; grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr) auto; gap: 8px; align-items: center; }
.ble-device.missing { opacity: .75; border-style: dashed; }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; }
.badge { display: inline-block; padding: 2px 6px; border-radius: 999px; font-size: 11px; border: 1px solid var(--divider-color, #ccc); color: var(--secondary-text-color, #555); }
.badge.ok { border-color: var(--success-color, var(--primary-color, #2e7d32)); color: var(--success-color, var(--primary-color, #2e7d32)); }
.badge.warn { border-color: var(--warning-color, #ef6c00); color: var(--warning-color, #ef6c00); }
.muted { color: var(--secondary-text-color, #666); }
.small { font-size: 12px; }
.divider { height: 1px; background: var(--divider-color, #e0e0e0); margin: 12px 0; }
.profile-card { border: 1px solid var(--divider-color, #e0e0e0); border-radius: 8px; padding: 10px; margin-bottom: 8px; }
.profile-color-dot { width: 14px; height: 14px; border-radius: 50%; display: inline-block; border: 1px solid var(--divider-color, #ccc); flex: 0 0 auto; }
.actions { margin-top: 12px; display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.toast {
  position: fixed; right: 18px; bottom: 18px; z-index: 99; max-width: min(440px, calc(100vw - 36px));
  padding: 11px 14px; border-radius: 8px; font-weight: 600;
  background: var(--card-background-color, #333); color: var(--primary-text-color, #fff);
  border: 1px solid var(--divider-color, #777);
  box-shadow: 0 4px 18px rgba(0,0,0,.25);
}
.toast.success { border-color: var(--success-color, var(--primary-color, #2e7d32)); color: var(--success-color, var(--primary-color, #2e7d32)); }
.toast.error { border-color: var(--error-color, #c62828); color: var(--error-color, #c62828); }
.empty { padding: 24px; text-align: center; color: var(--secondary-text-color, #666); }
.pad { padding: 12px; }
@media (max-width: 960px) {
  .app { padding: 10px; }
  .pane-grid, .pane-grid.wide-left, .calib-layout { grid-template-columns: 1fr; }
  .ble-device { grid-template-columns: 1fr; }
  .brand { font-size: 19px; }
}
`;

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function isPrivateBleIdentityKey(address) {
  return /^PRIVATE_BLE:[0-9A-F]{32}$/.test(
    String(address || "").trim().toUpperCase(),
  );
}

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

function finiteNumber(value) {
  if (value === null || value === undefined || value === "") return null;
  if (typeof value === "boolean") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function parseHaNumber(value) {
  if (value === null || value === undefined || typeof value === "boolean") {
    return null;
  }
  const text = String(value).trim().toLowerCase();
  if (
    text === "" ||
    text === "unknown" ||
    text === "unavailable" ||
    text === "none" ||
    text === "null"
  ) {
    return null;
  }
  const number = Number(text);
  return Number.isFinite(number) ? number : null;
}

function parseTargetXY(x, y, distance) {
  const rawX = parseHaNumber(x);
  let rawY = null;
  if (y !== null && y !== undefined && String(y).trim() !== "") {
    rawY = parseHaNumber(y);
  }
  if (rawY === null && distance !== null && distance !== undefined && String(distance).trim() !== "") {
    rawY = parseHaNumber(distance);
  }
  if (rawX === null || rawY === null) return null;
  if (rawX === 0 && rawY === 0) return null;
  return { rawX, rawY };
}

function setAttr(node, name, value) {
  const text = value === null || value === undefined ? "" : String(value);
  if (node.getAttribute(name) !== text) node.setAttribute(name, text);
}

function setText(node, value) {
  const text = String(value ?? "");
  if (node.textContent !== text) node.textContent = text;
}

function svgEl(name, attrs = {}) {
  const node = document.createElementNS(SVG_NS, name);
  for (const [key, value] of Object.entries(attrs)) {
    if (value !== undefined && value !== null) node.setAttribute(key, String(value));
  }
  return node;
}

function normalizePrefix(prefix) {
  return String(prefix ?? "")
    .trim()
    .toLowerCase()
    .replace(/^sensor\./, "");
}

function expectedEntityIds(prefix, count = 3) {
  const clean = normalizePrefix(prefix);
  if (!clean) return [];
  const total = Math.max(1, Math.min(3, Number(count) || 3));
  const ids = [];
  for (let target = 1; target <= total; target += 1) {
    ids.push(`sensor.${clean}_target_${target}_x`);
    ids.push(`sensor.${clean}_target_${target}_y`);
    ids.push(`sensor.${clean}_target_${target}_distance`);
  }
  return ids;
}

function shortTargetId(id) {
  const value = String(id ?? "");
  const suffix = value.includes("_") ? value.split("_").pop() : value;
  return `G-${suffix.slice(-4).toUpperCase()}`;
}

function validHexColor(value) {
  return typeof value === "string" && /^#[0-9a-fA-F]{6}$/.test(value);
}

function makeId(prefix) {
  const randomPart =
    typeof crypto !== "undefined" && crypto.randomUUID
      ? crypto.randomUUID().replace(/-/g, "").slice(0, 12)
      : `${Date.now().toString(16)}${Math.random().toString(16).slice(2, 10)}`;
  return `${prefix}_${randomPart}`;
}

function formatAge(iso) {
  if (!iso) return "—";
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return "—";
  const seconds = Math.max(0, (Date.now() - ts) / 1000);
  if (seconds < 60) return `${seconds.toFixed(1)}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  return `${Math.floor(seconds / 3600)}h ago`;
}

function getMapBounds(rooms, state) {
  const points = [];
  const addPoint = (rawX, rawY) => {
    const x = finiteNumber(rawX);
    const y = finiteNumber(rawY);
    if (x === null || y === null) return;
    points.push({ x, y });
  };
  for (const room of rooms) {
    for (const point of room.polygon || []) addPoint(point.x, point.y);
    for (const sensor of room.sensors || []) addPoint(sensor.x, sensor.y);
  }
  if (state && typeof state === "object") {
    for (const observation of Object.values(state.observations || {})) {
      if (observation && observation.valid) addPoint(observation.x, observation.y);
    }
    for (const target of Object.values(state.global_targets || {})) {
      if (target) addPoint(target.x, target.y);
    }
  }
  if (!points.length) return null;
  const xs = points.map((point) => point.x);
  const ys = points.map((point) => point.y);
  let minX = Math.min(...xs);
  let maxX = Math.max(...xs);
  let minY = Math.min(...ys);
  let maxY = Math.max(...ys);
  const spanX = Math.max(1, maxX - minX);
  const spanY = Math.max(1, maxY - minY);
  const marginX = Math.max(150, spanX * 0.08);
  const marginY = Math.max(150, spanY * 0.08);
  minX -= marginX;
  maxX += marginX;
  minY -= marginY;
  maxY += marginY;
  // Snap outward to 500 mm cells so small target movements do not cause the
  // viewport to jitter on every update.
  const step = 500;
  return {
    minX: Math.floor(minX / step) * step,
    minY: Math.floor(minY / step) * step,
    maxX: Math.ceil(maxX / step) * step,
    maxY: Math.ceil(maxY / step) * step,
  };
}

function expandBounds(bounds, minSpan = 500) {
  let { minX, minY, maxX, maxY } = bounds;
  const width = maxX - minX;
  const height = maxY - minY;
  if (width < minSpan) {
    const pad = (minSpan - width) / 2;
    minX -= pad;
    maxX += pad;
  }
  if (height < minSpan) {
    const pad = (minSpan - height) / 2;
    minY -= pad;
    maxY += pad;
  }
  return { minX, minY, maxX, maxY };
}

function createViewport(bounds, width, height, padding = PADDING) {
  const spanX = Math.max(1, bounds.maxX - bounds.minX);
  const spanY = Math.max(1, bounds.maxY - bounds.minY);
  const scale = Math.min((width - padding * 2) / spanX, (height - padding * 2) / spanY);
  const renderedWidth = spanX * scale;
  const renderedHeight = spanY * scale;
  const offsetX = (width - renderedWidth) / 2;
  const offsetY = (height - renderedHeight) / 2;
  return {
    scale,
    offsetX,
    offsetY,
    renderedWidth,
    renderedHeight,
    mapX: (x) => offsetX + (Number(x) - bounds.minX) * scale,
    mapY: (y) => offsetY + (Number(y) - bounds.minY) * scale,
    invertX: (svgX) => bounds.minX + (svgX - offsetX) / scale,
    invertY: (svgY) => bounds.minY + (svgY - offsetY) / scale,
  };
}

function pointsString(points, viewport) {
  return points
    .map(
      (point) =>
        `${viewport.mapX(point.x).toFixed(2)},${viewport.mapY(point.y).toFixed(2)}`,
    )
    .join(" ");
}

function niceGridStep(span) {
  const raw = Math.max(1, span / 6);
  const power = 10 ** Math.floor(Math.log10(raw));
  const fraction = raw / power;
  let nice = 10;
  if (fraction <= 1) nice = 1;
  else if (fraction <= 2) nice = 2;
  else if (fraction <= 5) nice = 5;
  return nice * power;
}

class PrismPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });

    this._hass = null;
    this._built = false;
    this._bootstrapped = false;
    this._bootstrap = null;

    this._rooms = {};
    this._profiles = [];
    this._settings = {};
    this._areas = [];
    this._radarCandidates = [];
    this._scanners = [];
    this._state = this._emptyState();
    this._bleDevices = [];
    this._bleScanners = [];
    this._bleAvailable = true;
    this._bleError = null;
    this._configRevision = null;

    this._roomsDraft = {};
    this._profilesDraft = [];
    this._settingsDraft = {};
    this._scannerOverridesText = "{}";
    this._roomsDraftDirty = false;
    this._profilesDraftDirty = false;
    this._settingsDraftDirty = false;

    this._activeTab = "map";
    this._settingsTab = "rooms";
    this._selectedRoomId = "";
    this._selectedSensorIndex = -1;
    this._profilesFilter = "";
    this._debugOpen = false;
    this._saving = false;
    this._pendingBleRender = false;
    this._pendingScannerRender = false;

    this._connectedConn = null;
    this._connecting = false;
    this._hassConnected = null;
    this._connectToken = 0;
    this._unsubState = null;
    this._unsubBle = null;
    this._retryTimer = null;
    this._detectionTimer = null;
    this._toastTimer = null;
    this._focusOutTimer = null;
    this._configRefreshTimer = null;
    this._pendingConfigRevision = null;
    this._mapRenderRaf = null;
    this._mapLayers = null;
    this._mapNodes = null;

    this._calibViewport = null;
    this._drag = null;
    this._suppressCalibClickUntil = 0;
    this._mapStats = null;

    this._onClick = this._handleClick.bind(this);
    this._onInput = this._handleInput.bind(this);
    this._onPointerDown = this._handlePointerDown.bind(this);
    this._onFocusOut = this._handleFocusOut.bind(this);
  }

  _emptyState() {
    return { updated_at: null, observations: {}, global_targets: {} };
  }

  connectedCallback() {
    this._buildShell();
    if (this._hass) {
      this._connect();
      if (this._bootstrapped) {
        this._renderAll();
      }
    }
  }

  disconnectedCallback() {
    this._teardownSubscriptions();
    if (this._detectionTimer) {
      clearTimeout(this._detectionTimer);
      this._detectionTimer = null;
    }
    if (this._toastTimer) {
      clearTimeout(this._toastTimer);
      this._toastTimer = null;
    }
    if (this._focusOutTimer) {
      clearTimeout(this._focusOutTimer);
      this._focusOutTimer = null;
    }
    if (this._configRefreshTimer) {
      clearTimeout(this._configRefreshTimer);
      this._configRefreshTimer = null;
    }
    if (this._mapRenderRaf !== null) {
      cancelAnimationFrame(this._mapRenderRaf);
      this._mapRenderRaf = null;
    }
    this._drag = null;
    this._removeDragListeners();
  }

  set hass(hass) {
    this._hass = hass;
    if (!hass) return;
    const connected = hass.connected !== false;
    if (this._hassConnected === false && connected) {
      this._hassConnected = true;
      if (this.isConnected) {
        this._teardownSubscriptions();
        this._connect();
      }
      return;
    }
    this._hassConnected = connected;
    if (!this.isConnected) return;
    const connection = hass.connection;
    if (connection && connection !== this._connectedConn) {
      this._connect();
    } else if (this._bootstrapped) {
      this._scheduleDetectionUpdate();
    }
  }

  get hass() {
    return this._hass;
  }

  _buildShell() {
    if (this._built) return;
    this._built = true;
    this.shadowRoot.innerHTML = `
      <style>${STYLES}</style>
      <div class="app">
        <header class="topbar">
          <div class="brand">PRISM</div>
          <nav class="tabs" aria-label="PRISM sections">
            <button class="tab-btn active" data-tab="map">Map</button>
            <button class="tab-btn" data-tab="settings">Settings</button>
          </nav>
        </header>
        <div id="banner" class="banner hidden"></div>
        <section id="view-map" class="view">
          <div class="map-toolbar">
            <div id="map-status" class="status">Loading PRISM...</div>
          </div>
          <div class="map-wrap">
            <svg id="map-svg" class="map-svg" viewBox="0 0 ${MAP_WIDTH} ${MAP_HEIGHT}" role="img" aria-label="PRISM presence map"></svg>
          </div>
          <details id="debug-details" class="debug">
            <summary>Raw debug JSON</summary>
            <pre id="debug-pre" class="debug-pre"></pre>
          </details>
        </section>
        <section id="view-settings" class="view hidden">
          <nav class="subtabs settings-subtabs" aria-label="PRISM settings sections">
            <button class="subtab-btn active" data-stab="rooms">Rooms &amp; Sensors</button>
            <button class="subtab-btn" data-stab="profiles">Profiles &amp; BLE devices</button>
            <button class="subtab-btn" data-stab="general">General</button>
          </nav>
          <div id="stab-rooms" class="stab"></div>
          <div id="stab-profiles" class="stab hidden"></div>
          <div id="stab-general" class="stab hidden"></div>
        </section>
        <div id="toast" class="toast hidden" role="status"></div>
      </div>
    `;

    this.shadowRoot.addEventListener("click", this._onClick);
    this.shadowRoot.addEventListener("input", this._onInput);
    this.shadowRoot.addEventListener("change", this._onInput);
    this.shadowRoot.addEventListener("pointerdown", this._onPointerDown);
    this.shadowRoot.addEventListener("focusout", this._onFocusOut);

    const details = this.shadowRoot.querySelector("#debug-details");
    if (details) {
      details.addEventListener("toggle", () => {
        this._debugOpen = details.open;
        if (details.open) this._updateDebug();
      });
    }
    this._initMapLayers();
  }

  _initMapLayers() {
    const svg = this.shadowRoot.querySelector("#map-svg");
    if (!svg) return;
    svg.replaceChildren();
    const layers = {};
    for (const name of ["rooms", "sensors", "observations", "targets"]) {
      const group = svgEl("g", { class: name });
      svg.appendChild(group);
      layers[name] = group;
    }
    this._mapLayers = layers;
    this._mapNodes = {
      rooms: new Map(),
      sensors: new Map(),
      observations: new Map(),
      targets: new Map(),
    };
  }

  _safeUnsub(unsub) {
    if (!unsub) return;
    try {
      if (typeof unsub === "function") {
        const result = unsub();
        if (result && typeof result.catch === "function") result.catch(() => {});
      } else if (typeof unsub.then === "function") {
        unsub
          .then((fn) => {
            if (typeof fn === "function") {
              try {
                fn();
              } catch (_) {}
            }
          })
          .catch(() => {});
      }
    } catch (_) {}
  }

  _teardownSubscriptions() {
    this._connectToken += 1;
    const stateUnsub = this._unsubState;
    const bleUnsub = this._unsubBle;
    this._unsubState = null;
    this._unsubBle = null;
    if (this._configRefreshTimer) {
      clearTimeout(this._configRefreshTimer);
      this._configRefreshTimer = null;
    }
    if (this._mapRenderRaf !== null) {
      cancelAnimationFrame(this._mapRenderRaf);
      this._mapRenderRaf = null;
    }
    this._safeUnsub(stateUnsub);
    this._safeUnsub(bleUnsub);
    if (this._retryTimer) {
      clearTimeout(this._retryTimer);
      this._retryTimer = null;
    }
    this._connectedConn = null;
    this._connecting = false;
  }

  _errorText(err) {
    if (!err) return "unknown error";
    if (typeof err === "string") return err;
    if (err.code === "unauthorized") {
      return (
        err.message ||
        "Admin privileges are required to change PRISM configuration"
      );
    }
    if (err.message) return String(err.message);
    if (err.code) return String(err.code);
    try {
      return JSON.stringify(err);
    } catch (_) {
      return String(err);
    }
  }

  _showBanner(text) {
    const banner = this.shadowRoot.querySelector("#banner");
    if (!banner) return;
    banner.textContent = text;
    banner.classList.toggle("hidden", !text);
  }

  _showToast(text, kind = "info") {
    const toast = this.shadowRoot.querySelector("#toast");
    if (!toast) return;
    toast.textContent = text;
    toast.className = `toast ${kind}`;
    toast.classList.remove("hidden");
    if (this._toastTimer) clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => {
      toast.classList.add("hidden");
      this._toastTimer = null;
    }, kind === "error" ? 7000 : 4000);
  }

  _scheduleRetry() {
    if (this._retryTimer) clearTimeout(this._retryTimer);
    this._retryTimer = setTimeout(() => {
      this._retryTimer = null;
      if (this.isConnected && this._hass) this._connect();
    }, 3000);
  }

  async _connect() {
    if (!this._hass || !this._hass.connection) return;
    const connection = this._hass.connection;
    if (this._connecting) return;
    if (
      this._connectedConn === connection &&
      (this._unsubState || this._unsubBle)
    ) {
      return;
    }

    this._teardownSubscriptions();
    const token = ++this._connectToken;
    this._connectedConn = connection;
    this._connecting = true;

    try {
      const boot = await this._hass.callWS({ type: "prism/get_bootstrap" });
      if (token !== this._connectToken) return;
      this._applyBootstrap(boot);
      this._showBanner("");

      const stateUnsub = await connection.subscribeMessage(
        (event) => {
          if (token !== this._connectToken) return;
          this._state =
            event && typeof event === "object" ? event : this._emptyState();
          if (
            event &&
            event.config_revision !== undefined &&
            this._configRevision !== null &&
            event.config_revision !== this._configRevision
          ) {
            this._pendingConfigRevision = event.config_revision;
            if (!this._saving) {
              this._pendingConfigRevision = null;
              this._scheduleBootstrapRefresh();
            }
          }
          if (this._activeTab === "map") this._scheduleMapRender();
        },
        { type: "prism/subscribe_state" },
      );
      if (token !== this._connectToken) {
        this._safeUnsub(stateUnsub);
        return;
      }
      this._unsubState = stateUnsub;

      const bleUnsub = await connection.subscribeMessage(
        (event) => {
          if (token !== this._connectToken) return;
          this._applyBleEvent(event);
        },
        { type: "prism/subscribe_ble" },
      );
      if (token !== this._connectToken) {
        this._safeUnsub(bleUnsub);
        return;
      }
      this._unsubBle = bleUnsub;
      this._connecting = false;
    } catch (err) {
      if (token !== this._connectToken) return;
      this._teardownSubscriptions();
      this._showBanner(`PRISM unavailable: ${this._errorText(err)} — retrying...`);
      this._scheduleRetry();
    }
  }

  _applyBootstrap(boot) {
    this._bootstrapped = true;
    this._bootstrap = boot || {};
    this._configRevision =
      this._bootstrap.config_revision !== undefined
        ? this._bootstrap.config_revision
        : null;
    if (
      this._pendingConfigRevision !== null &&
      this._pendingConfigRevision === this._configRevision
    ) {
      this._pendingConfigRevision = null;
    }
    this._rooms = clone(this._bootstrap.rooms || {});
    this._profiles = clone(this._bootstrap.profiles || []);
    this._settings = clone(this._bootstrap.settings || {});
    this._areas = Array.isArray(this._bootstrap.areas)
      ? this._bootstrap.areas
      : [];
    this._radarCandidates = Array.isArray(this._bootstrap.radar_candidates)
      ? this._bootstrap.radar_candidates
      : [];
    this._bleAvailable = this._bootstrap.ble_available !== false;
    this._bleError = this._bootstrap.ble_error || null;
    this._scanners = Array.isArray(this._bootstrap.scanners)
      ? this._bootstrap.scanners
      : [];
    this._state =
      this._bootstrap.state && typeof this._bootstrap.state === "object"
        ? this._bootstrap.state
        : this._emptyState();
    if (Array.isArray(this._bootstrap.ble_devices)) {
      this._bleDevices = this._bootstrap.ble_devices;
    }
    this._bleScanners = this._scanners;

    if (!this._roomsDraftDirty) {
      this._roomsDraft = clone(this._rooms);
      if (
        !this._selectedRoomId ||
        !Object.prototype.hasOwnProperty.call(
          this._roomsDraft,
          this._selectedRoomId,
        )
      ) {
        const ids = Object.keys(this._roomsDraft).sort();
        this._selectedRoomId = ids[0] || "";
      }
      this._normalizeSelectedSensor();
    }

    if (!this._profilesDraftDirty) {
      this._profilesDraft = clone(this._profiles);
    }

    if (!this._settingsDraftDirty) {
      this._settingsDraft = clone(this._settings);
      this._scannerOverridesText = JSON.stringify(
        this._settingsDraft.scanner_area_overrides || {},
        null,
        2,
      );
    }

    this._renderAll();
  }

  _applyBleEvent(event) {
    const previousBleAvailable = this._bleAvailable;
    const previousBleError = this._bleError;
    const previousScannersSignature = JSON.stringify(this._bleScanners || []);
    let scannersChanged = false;
    if (Array.isArray(event)) {
      this._bleDevices = event;
    } else if (event && typeof event === "object") {
      if (Array.isArray(event.devices)) this._bleDevices = event.devices;
      if (Array.isArray(event.scanners)) {
        const nextSignature = JSON.stringify(event.scanners);
        scannersChanged = nextSignature !== previousScannersSignature;
        this._bleScanners = event.scanners;
        this._scanners = event.scanners;
      }
      if (event.ble_available !== undefined) {
        this._bleAvailable = event.ble_available !== false;
      }
      if (event.ble_error !== undefined) {
        this._bleError = event.ble_error || null;
      }
    }
    if (
      previousBleAvailable !== this._bleAvailable ||
      previousBleError !== this._bleError
    ) {
      this._updateBleAvailabilityBanner();
    }
    if (this._activeTab === "map") {
      this._updateMapStatus();
    }
    if (this._activeTab === "settings" && this._settingsTab === "profiles") {
      const active = this.shadowRoot.activeElement;
      const focusedInList = (selector) =>
        Boolean(
          active &&
            active.closest &&
            active.closest(selector) &&
            (active.tagName === "SELECT" ||
              active.tagName === "INPUT" ||
              active.tagName === "BUTTON"),
        );
      if (focusedInList("#ble-device-list")) {
        this._pendingBleRender = true;
      } else {
        this._renderBleDeviceList();
      }
      this._updateProfileCardSummaries();
      if (scannersChanged) {
        if (focusedInList("#scanner-list")) {
          this._pendingScannerRender = true;
        } else {
          this._renderScannerList();
        }
      }
    }
  }

  _scheduleBootstrapRefresh() {
    if (this._configRefreshTimer) return;
    this._configRefreshTimer = setTimeout(async () => {
      this._configRefreshTimer = null;
      if (!this.isConnected || !this._hass || !this._hass.connection) return;
      try {
        const boot = await this._hass.callWS({ type: "prism/get_bootstrap" });
        if (!this.isConnected) return;
        this._applyBootstrap(boot);
      } catch (err) {
        console.warn("PRISM bootstrap refresh failed", err);
      }
    }, 150);
  }

  _handleFocusOut() {
    if (!this._pendingBleRender && !this._pendingScannerRender) return;
    const renderBle = this._pendingBleRender;
    const renderScanners = this._pendingScannerRender;
    this._pendingBleRender = false;
    this._pendingScannerRender = false;
    if (this._focusOutTimer) clearTimeout(this._focusOutTimer);
    this._focusOutTimer = setTimeout(() => {
      this._focusOutTimer = null;
      if (!this._activeTab || this._activeTab !== "settings") return;
      if (this._settingsTab !== "profiles") return;
      if (renderBle) this._renderBleDeviceList();
      if (renderScanners) this._renderScannerList();
    }, 0);
  }

  _scheduleMapRender() {
    if (!this._built || this._activeTab !== "map") return;
    if (this._mapRenderRaf !== null) return;
    this._mapRenderRaf = requestAnimationFrame(() => {
      this._mapRenderRaf = null;
      if (this._activeTab === "map") this._renderMap();
    });
  }

  _markDirty(kind) {
    if (kind === "rooms") this._roomsDraftDirty = true;
    if (kind === "profiles") this._profilesDraftDirty = true;
    if (kind === "settings") this._settingsDraftDirty = true;
  }

  _normalizeSelectedSensor() {
    const room = this._roomsDraft[this._selectedRoomId];
    const sensorCount = room && Array.isArray(room.sensors) ? room.sensors.length : 0;
    if (sensorCount === 0) {
      this._selectedSensorIndex = -1;
    } else if (
      this._selectedSensorIndex < 0 ||
      this._selectedSensorIndex >= sensorCount
    ) {
      this._selectedSensorIndex =
        this._selectedSensorIndex < 0 ? 0 : sensorCount - 1;
    }
  }

  // ------------------------------------------------------------------
  // Shared hass state helpers
  // ------------------------------------------------------------------
  _getHassState(entityId) {
    const states = this._hass && this._hass.states;
    if (!states) return null;
    if (typeof states.get === "function") {
      const state = states.get(entityId);
      if (state) return state;
    }
    return states[entityId] || null;
  }

  _sensorDetection(sensor) {
    const prefix = normalizePrefix(sensor && sensor.entity_prefix);
    const count = Math.max(
      1,
      Math.min(3, Number(sensor && sensor.target_count) || 3),
    );
    if (!prefix) {
      return {
        expected: [],
        present: [],
        validTargets: [],
        invalidTargets: [],
        complete: false,
        level: "none",
        text: "No entity prefix set",
      };
    }
    const expected = expectedEntityIds(prefix, count);
    const present = expected.filter((id) => {
      const state = this._getHassState(id);
      return state !== null && state !== undefined;
    });
    if (!present.length) {
      return {
        expected,
        present,
        validTargets: [],
        invalidTargets: Array.from({ length: count }, (_, i) => i + 1),
        complete: false,
        level: "none",
        text: `No radar entities found (sensor.${prefix}_target_*)`,
      };
    }

    const stateValue = (id) => {
      const state = this._getHassState(id);
      return state ? state.state : null;
    };
    const numeric = (value) => parseHaNumber(value) !== null;
    const invalidEntities = present.filter((id) => !numeric(stateValue(id)));
    const validTargets = [];
    const invalidTargets = [];
    for (let target = 1; target <= count; target += 1) {
      const x = stateValue(`sensor.${prefix}_target_${target}_x`);
      const y = stateValue(`sensor.${prefix}_target_${target}_y`);
      const distance = stateValue(
        `sensor.${prefix}_target_${target}_distance`,
      );
      if (parseTargetXY(x, y, distance)) validTargets.push(target);
      else invalidTargets.push(target);
    }

    const healthy =
      present.length === expected.length &&
      invalidEntities.length === 0 &&
      validTargets.length === count;
    if (healthy) {
      return {
        expected,
        present,
        validTargets,
        invalidTargets,
        complete: true,
        level: "ok",
        text: `Detected ${validTargets.length}/${count} valid radar targets (${present.length}/${expected.length} entities)`,
      };
    }
    if (validTargets.length > 0) {
      return {
        expected,
        present,
        validTargets,
        invalidTargets,
        complete: false,
        level: "partial",
        text: `Partial: ${validTargets.length}/${count} targets valid · ${present.length}/${expected.length} entities present · ${invalidEntities.length} invalid state(s)`,
      };
    }
    return {
      expected,
      present,
      validTargets,
      invalidTargets,
      complete: false,
      level: "invalid",
      text: `Radar entities present but values are unavailable/invalid (${present.length}/${expected.length})`,
    };
  }

  _scheduleDetectionUpdate() {
    if (this._detectionTimer) return;
    this._detectionTimer = setTimeout(() => {
      this._detectionTimer = null;
      this._updateDetectionUI();
    }, 120);
  }

  _updateDetectionUI() {
    const nodes = this.shadowRoot.querySelectorAll("[data-radar-index]");
    for (const node of nodes) {
      const roomId = node.getAttribute("data-radar-room");
      const index = Number(node.getAttribute("data-radar-index"));
      const room = this._roomsDraft[roomId];
      const sensor = room && Array.isArray(room.sensors) ? room.sensors[index] : null;
      if (!sensor) continue;
      const detection = this._sensorDetection(sensor);
      node.textContent = detection.text;
      node.className = `detect ${detection.level}`;
    }
  }

  // ------------------------------------------------------------------
  // Rendering / tabs
  // ------------------------------------------------------------------
  _renderAll() {
    const tabs = this.shadowRoot.querySelectorAll("[data-tab]");
    tabs.forEach((button) => {
      button.classList.toggle(
        "active",
        button.getAttribute("data-tab") === this._activeTab,
      );
    });
    const subtabs = this.shadowRoot.querySelectorAll("[data-stab]");
    subtabs.forEach((button) => {
      button.classList.toggle(
        "active",
        button.getAttribute("data-stab") === this._settingsTab,
      );
    });

    const mapView = this.shadowRoot.querySelector("#view-map");
    const settingsView = this.shadowRoot.querySelector("#view-settings");
    if (mapView) mapView.classList.toggle("hidden", this._activeTab !== "map");
    if (settingsView)
      settingsView.classList.toggle("hidden", this._activeTab !== "settings");

    for (const key of ["rooms", "profiles", "general"]) {
      const pane = this.shadowRoot.querySelector(`#stab-${key}`);
      if (pane) {
        pane.classList.toggle(
          "hidden",
          !(this._activeTab === "settings" && this._settingsTab === key),
        );
      }
    }

    if (this._activeTab === "map") {
      this._renderMap();
    } else if (this._activeTab === "settings") {
      this._renderSettingsActive();
    }
  }

  _renderSettingsActive() {
    if (this._settingsTab === "rooms") this._renderRoomsTab();
    else if (this._settingsTab === "profiles") this._renderProfilesTab();
    else this._renderGeneralTab();
  }

  // ------------------------------------------------------------------
  // Map rendering
  // ------------------------------------------------------------------
  _normaliseRooms(rawRooms) {
    return Object.entries(rawRooms || {})
      .map(([id, room]) => ({
        ...room,
        id,
        polygon: Array.isArray(room.polygon)
          ? room.polygon
              .map((point) => ({
                x: finiteNumber(point.x),
                y: finiteNumber(point.y),
              }))
              .filter((point) => point.x !== null && point.y !== null)
          : [],
        sensors: Array.isArray(room.sensors) ? room.sensors : [],
      }))
      .filter((room) => room.polygon.length >= 3)
      .sort((a, b) =>
        String(a.name || a.id).localeCompare(String(b.name || b.id)),
      );
  }

  _clearMapNodes() {
    if (!this._mapLayers || !this._mapNodes) return;
    for (const name of ["rooms", "sensors", "observations", "targets"]) {
      const layer = this._mapLayers[name];
      while (layer.firstChild) layer.removeChild(layer.firstChild);
      this._mapNodes[name].clear();
    }
  }

  _syncMapNodes(layer, nodesMap, items, createFn, updateFn) {
    const seen = new Set();
    items.forEach((item, index) => {
      let node = nodesMap.get(item.key);
      if (!node) {
        node = createFn(item);
        nodesMap.set(item.key, node);
      }
      updateFn(node, item);
      seen.add(item.key);
      const reference = layer.children[index] || null;
      if (reference !== node) {
        layer.insertBefore(node, reference);
      }
    });
    for (const [key, node] of Array.from(nodesMap.entries())) {
      if (seen.has(key)) continue;
      node.remove();
      nodesMap.delete(key);
    }
  }

  _createMapRoomNode() {
    const group = svgEl("g", { class: "room" });
    const polygon = svgEl("polygon", { class: "room-shape" });
    const title = svgEl("title");
    polygon.appendChild(title);
    const label = svgEl("text", {
      class: "room-label",
      "text-anchor": "middle",
      "dominant-baseline": "middle",
    });
    group.appendChild(polygon);
    group.appendChild(label);
    group._prism = { polygon, title, label };
    return group;
  }

  _createMapSensorNode() {
    const group = svgEl("g", { class: "sensor" });
    const title = svgEl("title");
    const line = svgEl("line", { class: "sensor-facing" });
    const dot = svgEl("circle", { class: "sensor-dot", r: "6" });
    const label = svgEl("text", { class: "sensor-label" });
    group.appendChild(title);
    group.appendChild(line);
    group.appendChild(dot);
    group.appendChild(label);
    group._prism = { title, line, dot, label };
    return group;
  }

  _createMapObservationNode() {
    const group = svgEl("g", { class: "observation" });
    const title = svgEl("title");
    const circle = svgEl("circle", { r: "4" });
    group.appendChild(title);
    group.appendChild(circle);
    group._prism = { title, circle };
    return group;
  }

  _createMapTargetNode() {
    const group = svgEl("g", { class: "target" });
    const title = svgEl("title");
    const halo = svgEl("circle", { class: "target-halo", r: "13" });
    const dot = svgEl("circle", { class: "target-dot", r: "7" });
    const label = svgEl("text", { class: "target-label" });
    group.appendChild(title);
    group.appendChild(halo);
    group.appendChild(dot);
    group.appendChild(label);
    group._prism = { title, halo, dot, label };
    return group;
  }

  _renderMap() {
    if (!this._built) return;
    const svg = this.shadowRoot.querySelector("#map-svg");
    const statusEl = this.shadowRoot.querySelector("#map-status");
    if (!svg || !statusEl) return;
    if (!this._mapLayers || !this._mapNodes) this._initMapLayers();
    if (!this._mapLayers || !this._mapNodes) return;

    if (!this._bootstrapped) {
      statusEl.textContent = "Loading PRISM...";
      return;
    }

    const rooms = this._normaliseRooms(this._rooms);
    const state = this._state || this._emptyState();
    const bounds = getMapBounds(rooms, state);
    if (!bounds) {
      this._clearMapNodes();
      statusEl.textContent =
        "No room polygons configured — add rooms and draw polygons in Settings.";
      this._mapStats = {
        rooms: 0,
        sensors: 0,
        observations: 0,
        targets: 0,
        outside: 0,
        noRooms: true,
      };
      this._updateDebug();
      return;
    }

    const targets = Object.values(state.global_targets || {}).sort((a, b) =>
      String(a.id).localeCompare(String(b.id)),
    );
    const observations = Object.values(state.observations || {}).sort((a, b) =>
      String(a.id).localeCompare(String(b.id)),
    );
    const viewport = createViewport(bounds, MAP_WIDTH, MAP_HEIGHT, PADDING);

    const roomItems = [];
    const sensorItems = [];
    let sensorCount = 0;
    for (const room of rooms) {
      const label = room.name || room.id;
      const centroid = room.polygon.reduce(
        (sum, point) => ({ x: sum.x + point.x, y: sum.y + point.y }),
        { x: 0, y: 0 },
      );
      centroid.x /= room.polygon.length;
      centroid.y /= room.polygon.length;
      roomItems.push({
        key: room.id,
        room,
        label,
        points: pointsString(room.polygon, viewport),
        cx: viewport.mapX(centroid.x),
        cy: viewport.mapY(centroid.y),
      });
      for (const sensor of room.sensors || []) {
        const x = finiteNumber(sensor.x);
        const y = finiteNumber(sensor.y);
        if (x === null || y === null) continue;
        const rotation = finiteNumber(sensor.rotation_degrees) ?? 0;
        const rad = (rotation * Math.PI) / 180;
        const endX = x + Math.sin(rad) * SENSOR_FACING_LENGTH_MM;
        const endY = y + Math.cos(rad) * SENSOR_FACING_LENGTH_MM;
        const px = viewport.mapX(x);
        const py = viewport.mapY(y);
        sensorCount += 1;
        sensorItems.push({
          key: `${room.id}:${sensor.id}`,
          roomLabel: label,
          sensorId: sensor.id,
          px,
          py,
          endX: viewport.mapX(endX),
          endY: viewport.mapY(endY),
        });
      }
    }

    const observationItems = [];
    for (const observation of observations) {
      if (!observation.valid) continue;
      const x = finiteNumber(observation.x);
      const y = finiteNumber(observation.y);
      if (x === null || y === null) continue;
      observationItems.push({
        key: String(observation.id),
        cls: observation.in_room
          ? "observation"
          : "observation observation-outside",
        title: `${observation.id}\nraw ${observation.raw_x}, ${observation.raw_y}\nroom ${observation.in_room || "none"}`,
        px: viewport.mapX(x),
        py: viewport.mapY(y),
      });
    }

    const targetItems = [];
    let outsideTargets = 0;
    for (const target of targets) {
      const x = finiteNumber(target.x);
      const y = finiteNumber(target.y);
      if (x === null || y === null) continue;
      const px = viewport.mapX(x);
      const py = viewport.mapY(y);
      const labelled = Boolean(target.profile_id && target.profile_name);
      const color = validHexColor(target.profile_color)
        ? target.profile_color
        : "#2ec4b6";
      const label = labelled
        ? String(target.profile_name)
        : shortTargetId(target.id);
      const classes = ["target"];
      if (labelled) classes.push("labelled");
      if (!target.in_room) classes.push("target-outside");
      const titleLines = [
        target.id,
        labelled
          ? `profile ${target.profile_name} (${target.profile_id}) confidence ${target.profile_confidence}`
          : "unlabelled",
        `${Math.round(x)}, ${Math.round(y)}`,
        `room ${target.in_room || "none"}`,
        `confidence ${target.confidence}`,
        `observations ${(target.observation_ids || []).join(", ")}`,
      ];
      if (target.profile_evidence) {
        titleLines.push(`evidence ${JSON.stringify(target.profile_evidence)}`);
      }
      if (!target.in_room) outsideTargets += 1;
      targetItems.push({
        key: String(target.id),
        cls: classes.join(" "),
        labelled,
        color,
        title: titleLines.join("\n"),
        label,
        px,
        py,
      });
    }

    this._syncMapNodes(
      this._mapLayers.rooms,
      this._mapNodes.rooms,
      roomItems,
      () => this._createMapRoomNode(),
      (node, item) => {
        const parts = node._prism;
        setAttr(parts.polygon, "points", item.points);
        setText(parts.title, item.label);
        setAttr(parts.label, "x", item.cx.toFixed(2));
        setAttr(parts.label, "y", item.cy.toFixed(2));
        setText(parts.label, item.label);
      },
    );

    this._syncMapNodes(
      this._mapLayers.sensors,
      this._mapNodes.sensors,
      sensorItems,
      () => this._createMapSensorNode(),
      (node, item) => {
        const parts = node._prism;
        setText(parts.title, `${item.roomLabel} / ${item.sensorId}`);
        setAttr(parts.line, "x1", item.px.toFixed(2));
        setAttr(parts.line, "y1", item.py.toFixed(2));
        setAttr(parts.line, "x2", item.endX.toFixed(2));
        setAttr(parts.line, "y2", item.endY.toFixed(2));
        setAttr(parts.dot, "cx", item.px.toFixed(2));
        setAttr(parts.dot, "cy", item.py.toFixed(2));
        setAttr(parts.label, "x", (item.px + 10).toFixed(2));
        setAttr(parts.label, "y", (item.py - 10).toFixed(2));
        setText(parts.label, String(item.sensorId ?? ""));
      },
    );

    this._syncMapNodes(
      this._mapLayers.observations,
      this._mapNodes.observations,
      observationItems,
      () => this._createMapObservationNode(),
      (node, item) => {
        const parts = node._prism;
        setAttr(node, "class", item.cls);
        setText(parts.title, item.title);
        setAttr(parts.circle, "cx", item.px.toFixed(2));
        setAttr(parts.circle, "cy", item.py.toFixed(2));
      },
    );

    this._syncMapNodes(
      this._mapLayers.targets,
      this._mapNodes.targets,
      targetItems,
      () => this._createMapTargetNode(),
      (node, item) => {
        const parts = node._prism;
        setAttr(node, "class", item.cls);
        if (item.labelled) {
          node.style.setProperty("--target-color", item.color);
        } else {
          node.style.removeProperty("--target-color");
        }
        setText(parts.title, item.title);
        setAttr(parts.halo, "cx", item.px.toFixed(2));
        setAttr(parts.halo, "cy", item.py.toFixed(2));
        setAttr(parts.dot, "cx", item.px.toFixed(2));
        setAttr(parts.dot, "cy", item.py.toFixed(2));
        setAttr(parts.label, "x", (item.px + 14).toFixed(2));
        setAttr(parts.label, "y", (item.py + 5).toFixed(2));
        setText(parts.label, item.label);
      },
    );

    this._mapStats = {
      rooms: roomItems.length,
      sensors: sensorCount,
      observations: observationItems.length,
      targets: targetItems.length,
      outside: outsideTargets,
      noRooms: false,
    };
    this._updateMapStatus();
    this._updateDebug();
  }

  _updateMapStatus() {
    const statusEl = this.shadowRoot.querySelector("#map-status");
    if (!statusEl) return;
    const stats = this._mapStats;
    if (!stats) {
      statusEl.textContent = this._bootstrapped
        ? "No room polygons configured."
        : "Loading PRISM...";
      return;
    }
    if (stats.noRooms) {
      statusEl.textContent =
        "No room polygons configured — add rooms and draw polygons in Settings.";
      return;
    }
    const bleCount = (this._bleDevices || []).length;
    const labelledCount = Object.values(
      (this._state && this._state.global_targets) || {},
    ).filter((target) => target.profile_id).length;
    statusEl.textContent =
      `${stats.rooms} rooms | ${stats.sensors} sensors | ${stats.targets} global targets` +
      (stats.outside > 0 ? ` | ${stats.outside} outside` : "") +
      (labelledCount > 0 ? ` | ${labelledCount} labelled` : "") +
      ` | ${stats.observations} observations | ${bleCount} BLE devices`;
  }

  _updateDebug() {
    const pre = this.shadowRoot.querySelector("#debug-pre");
    if (!pre || !this._debugOpen) return;
    pre.textContent = JSON.stringify(
      {
        map: this._rooms,
        state: this._state,
        ble_devices: this._bleDevices,
        scanners: this._bleScanners,
      },
      null,
      2,
    );
  }

  // ------------------------------------------------------------------
  // Rooms & sensors calibration UI
  // ------------------------------------------------------------------
  _renderRoomsTab(preserveCalibViewport = false) {
    const pane = this.shadowRoot.querySelector("#stab-rooms");
    if (!pane) return;

    const roomIds = Object.keys(this._roomsDraft);
    if (
      !this._selectedRoomId ||
      !Object.prototype.hasOwnProperty.call(
        this._roomsDraft,
        this._selectedRoomId,
      )
    ) {
      const sorted = roomIds.sort((a, b) =>
        String(this._roomsDraft[a].name || a).localeCompare(
          String(this._roomsDraft[b].name || b),
        ),
      );
      this._selectedRoomId = sorted[0] || "";
    }
    this._normalizeSelectedSensor();

    const areaOptions = this._areas.length
      ? this._areas
          .map(
            (area) =>
              `<option value="${escapeHtml(area.id)}">${escapeHtml(area.name)} (${escapeHtml(area.id)})</option>`,
          )
          .join("")
      : `<option value="">No HA Areas found</option>`;

    const sortedRooms = Object.entries(this._roomsDraft).sort((a, b) =>
      String(a[1].name || a[0]).localeCompare(String(b[1].name || b[0])),
    );
    const roomButtons = sortedRooms
      .map(([roomId, room]) => {
        const active = roomId === this._selectedRoomId ? " active" : "";
        const pointCount = Array.isArray(room.polygon) ? room.polygon.length : 0;
        const sensorCount = Array.isArray(room.sensors)
          ? room.sensors.length
          : 0;
        return `<button class="room-btn${active}" data-action="select-room" data-room-id="${escapeHtml(roomId)}">
          <span>${escapeHtml(room.name || roomId)}</span>
          <span class="muted small">${pointCount} pts · ${sensorCount} sensors</span>
        </button>`;
      })
      .join("");

    const room = this._roomsDraft[this._selectedRoomId];
    let editorHtml = "";
    if (!room) {
      editorHtml = `<div class="card empty">
        <h3>No room selected</h3>
        <p class="hint">Add a room from one of your Home Assistant Areas on the left, then draw its polygon on the canvas and add radar sensors.</p>
      </div>`;
    } else {
      const sensorCards = (room.sensors || [])
        .map((sensor, index) => {
          const selected = index === this._selectedSensorIndex ? " selected" : "";
          const detection = this._sensorDetection(sensor);
          const targetCount = Math.max(
            1,
            Math.min(3, Number(sensor.target_count) || 3),
          );
          return `<div class="sensor-card${selected}">
            <div class="sensor-card-head" data-action="select-sensor" data-sensor-index="${index}">
              <span>${escapeHtml(sensor.id || `Sensor ${index + 1}`)}</span>
              <button class="small" data-action="remove-sensor" data-sensor-index="${index}" title="Remove sensor">Remove</button>
            </div>
            <div class="row">
              <label class="field grow">Sensor ID
                <input type="text" data-sensor-index="${index}" data-sensor-field="id" value="${escapeHtml(sensor.id ?? "")}" placeholder="radar_1">
              </label>
              <label class="field grow">Entity prefix
                <input type="text" data-sensor-index="${index}" data-sensor-field="entity_prefix" value="${escapeHtml(sensor.entity_prefix ?? "")}" placeholder="epp_office">
              </label>
            </div>
            <div class="row" style="margin-top:8px">
              <label class="field grow">Target count
                <select data-sensor-index="${index}" data-sensor-field="target_count">
                  ${[1, 2, 3]
                    .map(
                      (n) =>
                        `<option value="${n}" ${n === targetCount ? "selected" : ""}>${n}</option>`,
                    )
                    .join("")}
                </select>
              </label>
              <label class="field grow">Rotation (deg)
                <input type="number" step="1" data-sensor-index="${index}" data-sensor-field="rotation_degrees" value="${escapeHtml(sensor.rotation_degrees ?? 0)}">
              </label>
            </div>
            <div class="row" style="margin-top:8px">
              <label class="field grow">X (mm)
                <input type="number" step="10" data-sensor-index="${index}" data-sensor-field="x" value="${escapeHtml(sensor.x ?? 0)}">
              </label>
              <label class="field grow">Y (mm)
                <input type="number" step="10" data-sensor-index="${index}" data-sensor-field="y" value="${escapeHtml(sensor.y ?? 0)}">
              </label>
            </div>
            <div class="detect ${detection.level}" data-radar-room="${escapeHtml(this._selectedRoomId)}" data-radar-index="${index}">${escapeHtml(detection.text)}</div>
          </div>`;
        })
        .join("");

      const candidateCards = this._radarCandidates.length
        ? this._radarCandidates
            .map((candidate) => {
              const areaText = candidate.area_name
                ? `${candidate.area_name} (${candidate.area_id})`
                : candidate.area_id || "area unassigned";
              const targets = (candidate.targets || []).join(", ") || "?";
              const matchRoom = candidate.area_id === this._selectedRoomId;
              const canApply =
                this._selectedSensorIndex >= 0 &&
                this._selectedSensorIndex < (room.sensors || []).length;
              return `<div class="candidate">
                <div>
                  <div><strong class="mono">${escapeHtml(candidate.entity_prefix)}</strong> ${matchRoom ? '<span class="badge ok">matches room area</span>' : ""}</div>
                  <div class="muted small">Area: ${escapeHtml(areaText)} · targets detected: ${escapeHtml(targets)}</div>
                </div>
                <button data-action="apply-candidate" data-prefix="${escapeHtml(candidate.entity_prefix)}" data-targets="${escapeHtml(candidate.max_target || 3)}" ${canApply ? "" : "disabled"}>Apply to selected sensor</button>
              </div>`;
            })
            .join("")
        : `<p class="hint">No radar sensor entities were detected in the entity registry. Entities should match <span class="mono">sensor.&lt;prefix&gt;_target_&lt;N&gt;_x</span>.</p>`;

      editorHtml = `<div class="card room-editor">
        <div class="row between">
          <h3>Edit room: ${escapeHtml(room.name || this._selectedRoomId)}</h3>
          <button class="danger" data-action="remove-room">Remove room</button>
        </div>
        <div class="row">
          <label class="field grow">Room name
            <input type="text" data-room-field="name" value="${escapeHtml(room.name ?? "")}">
          </label>
          <div class="hint">HA Area ID: <span class="mono">${escapeHtml(this._selectedRoomId)}</span></div>
        </div>
        <div class="calib-layout" style="margin-top:12px">
          <div>
            <div id="calib-canvas" class="calib-canvas"></div>
            <p class="hint">Click the canvas to add polygon points. Drag points to move them. Drag a radar sensor dot to place it. The orange line shows the 650 mm facing direction.</p>
          </div>
          <div class="stack">
            <div>
              <h4>Polygon (${(room.polygon || []).length} points)</h4>
              <div class="row">
                <button data-action="polygon-undo">Undo point</button>
                <button data-action="polygon-clear">Clear polygon</button>
                <button data-action="fit-calib-view">Fit view</button>
              </div>
              <p class="hint">At least 3 points are required. Coordinates are millimetres. You can also edit vertex X/Y values precisely:</p>
              <div class="vertex-list">
                ${(room.polygon || [])
                  .map(
                    (point, vertexIndex) => `<div class="vertex-row">
                      <span class="muted small">${vertexIndex + 1}</span>
                      <input type="number" step="10" data-vertex-index="${vertexIndex}" data-vertex-field="x" value="${escapeHtml(point.x ?? "")}" placeholder="X mm" title="Vertex ${vertexIndex + 1} X (mm)">
                      <input type="number" step="10" data-vertex-index="${vertexIndex}" data-vertex-field="y" value="${escapeHtml(point.y ?? "")}" placeholder="Y mm" title="Vertex ${vertexIndex + 1} Y (mm)">
                      <button class="small" data-action="remove-vertex" data-vertex-index="${vertexIndex}" title="Remove vertex">×</button>
                    </div>`,
                  )
                  .join("") || '<p class="hint">No polygon points yet — click the canvas to add corners.</p>'}
              </div>
            </div>
            <div>
              <div class="row between">
                <h4>Radar sensors</h4>
                <button data-action="add-sensor">Add sensor</button>
              </div>
              ${sensorCards || '<p class="hint">No sensors configured for this room yet.</p>'}
            </div>
          </div>
        </div>
        <div class="divider"></div>
        <h4>Detected radar sensor candidates</h4>
        ${candidateCards}
        <div class="actions">
          <button class="primary" data-action="save-rooms">Save rooms</button>
          <span class="muted small">Saves all rooms and sensors to Home Assistant storage.</span>
        </div>
      </div>`;
    }

    pane.innerHTML = `<div class="pane-grid">
      <aside class="stack">
        <div class="card">
          <h3>Rooms</h3>
          <label class="field">Add room from HA Area
            <select id="area-to-add">${areaOptions}</select>
          </label>
          <button style="margin-top:8px;width:100%" data-action="add-room">Add room</button>
          <div class="room-list">${roomButtons || '<p class="hint">No rooms configured yet.</p>'}</div>
        </div>
      </aside>
      <div>${editorHtml}</div>
    </div>`;

    this._renderCalibrationSvg({ preserveViewport: preserveCalibViewport });
  }

  _renderCalibrationSvg(options = {}) {
    const preserveViewport = Boolean(options && options.preserveViewport);
    const container = this.shadowRoot.querySelector("#calib-canvas");
    if (!container) {
      this._calibViewport = null;
      return;
    }
    const room = this._roomsDraft[this._selectedRoomId];
    if (!room) {
      container.innerHTML = `<div class="hint pad">Select or add a room to edit its polygon.</div>`;
      this._calibViewport = null;
      return;
    }

    const polygonMarkers = (room.polygon || [])
      .map((point, index) => ({
        index,
        x: finiteNumber(point && point.x),
        y: finiteNumber(point && point.y),
      }))
      .filter((item) => item.x !== null && item.y !== null);
    const rawSensors = Array.isArray(room.sensors) ? room.sensors : [];
    const sensorPoints = rawSensors
      .map((sensor, index) => ({
        index,
        sensor,
        x: finiteNumber(sensor && sensor.x),
        y: finiteNumber(sensor && sensor.y),
      }))
      .filter((item) => item.x !== null && item.y !== null);

    const allPoints = [...polygonMarkers, ...sensorPoints];
    let bounds;
    let viewport;
    const frozen = this._drag && this._drag.viewport ? this._drag.viewport : null;
    if (frozen) {
      bounds = frozen.bounds;
      viewport = frozen.viewport;
    } else if (
      preserveViewport &&
      this._calibViewport &&
      this._calibViewport.roomId === this._selectedRoomId
    ) {
      // Keep the current viewport stable while adding points so clicks map
      // predictably; use the Fit view button (or reopen the room) to refit.
      bounds = this._calibViewport.bounds;
      viewport = this._calibViewport.viewport;
    } else if (!allPoints.length) {
      bounds = { ...DEFAULT_BOUNDS };
      viewport = createViewport(bounds, CALIB_WIDTH, CALIB_HEIGHT, PADDING);
    } else {
      // Fit all existing draft polygon points and sensor points on initial
      // load/room edit; while dragging, the frozen viewport above prevents jumps.
      const xs = allPoints.map((point) => point.x);
      const ys = allPoints.map((point) => point.y);
      bounds = expandBounds(
        {
          minX: Math.min(...xs),
          minY: Math.min(...ys),
          maxX: Math.max(...xs),
          maxY: Math.max(...ys),
        },
        2000,
      );
      viewport = createViewport(bounds, CALIB_WIDTH, CALIB_HEIGHT, PADDING);
    }
    this._calibViewport = { bounds, viewport, roomId: this._selectedRoomId };

    const parts = [
      `<rect data-calib-bg="1" class="calib-bg" x="0" y="0" width="${CALIB_WIDTH}" height="${CALIB_HEIGHT}"></rect>`,
    ];

    const step = niceGridStep(Math.max(bounds.maxX - bounds.minX, bounds.maxY - bounds.minY));
    const gridLines = [];
    const gridLabels = [];
    const startX = Math.floor(bounds.minX / step) * step;
    const startY = Math.floor(bounds.minY / step) * step;
    for (let x = startX; x <= bounds.maxX + step * 0.001; x += step) {
      const px = viewport.mapX(x);
      if (px < 0 || px > CALIB_WIDTH) continue;
      gridLines.push(
        `<line x1="${px.toFixed(2)}" y1="0" x2="${px.toFixed(2)}" y2="${CALIB_HEIGHT}"></line>`,
      );
      gridLabels.push(
        `<text x="${(px + 3).toFixed(2)}" y="12">${Math.round(x)}</text>`,
      );
    }
    for (let y = startY; y <= bounds.maxY + step * 0.001; y += step) {
      const py = viewport.mapY(y);
      if (py < 0 || py > CALIB_HEIGHT) continue;
      gridLines.push(
        `<line x1="0" y1="${py.toFixed(2)}" x2="${CALIB_WIDTH}" y2="${py.toFixed(2)}"></line>`,
      );
      gridLabels.push(
        `<text x="3" y="${(py - 3).toFixed(2)}">${Math.round(y)}</text>`,
      );
    }
    parts.push(
      `<g class="calib-grid">${gridLines.join("")}${gridLabels.join("")}</g>`,
    );

    if (polygonMarkers.length >= 3) {
      parts.push(
        `<polygon class="calib-poly" points="${pointsString(polygonMarkers, viewport)}"></polygon>`,
      );
    } else if (polygonMarkers.length >= 2) {
      parts.push(
        `<polyline class="calib-polyline" points="${pointsString(polygonMarkers, viewport)}"></polyline>`,
      );
    }

    polygonMarkers.forEach((point) => {
      const px = viewport.mapX(point.x);
      const py = viewport.mapY(point.y);
      parts.push(
        `<circle class="calib-point" data-calib-point="${point.index}" cx="${px.toFixed(2)}" cy="${py.toFixed(2)}" r="7"><title>Point ${point.index + 1}: ${Math.round(point.x)}, ${Math.round(point.y)} mm</title></circle>`,
      );
    });

    for (const item of sensorPoints) {
      const { index, sensor, x, y } = item;
      const rotation = finiteNumber(sensor.rotation_degrees) ?? 0;
      const rad = (rotation * Math.PI) / 180;
      const endX = x + Math.sin(rad) * SENSOR_FACING_LENGTH_MM;
      const endY = y + Math.cos(rad) * SENSOR_FACING_LENGTH_MM;
      const px = viewport.mapX(x);
      const py = viewport.mapY(y);
      const active = index === this._selectedSensorIndex ? " active" : "";
      parts.push(
        `<g class="calib-sensor${active}" data-calib-sensor="${index}">
          <title>${escapeHtml(`${sensor.id || `Sensor ${index + 1}`} (${Math.round(x)}, ${Math.round(y)})`)}</title>
          <line x1="${px.toFixed(2)}" y1="${py.toFixed(2)}" x2="${viewport.mapX(endX).toFixed(2)}" y2="${viewport.mapY(endY).toFixed(2)}"></line>
          <circle cx="${px.toFixed(2)}" cy="${py.toFixed(2)}" r="9"></circle>
          <text x="${(px + 12).toFixed(2)}" y="${(py - 10).toFixed(2)}">${escapeHtml(sensor.id || `S${index + 1}`)}</text>
        </g>`,
      );
    }

    container.innerHTML = `<svg id="calib-svg" class="calib-svg" viewBox="0 0 ${CALIB_WIDTH} ${CALIB_HEIGHT}" preserveAspectRatio="xMidYMid meet">${parts.join("")}</svg>`;
  }

  _clientToWorld(event) {
    if (!this._calibViewport) return null;
    const svg = this.shadowRoot.querySelector("#calib-svg");
    if (!svg) return null;
    const rect = svg.getBoundingClientRect();
    if (!rect.width || !rect.height) return null;
    const svgX = ((event.clientX - rect.left) / rect.width) * CALIB_WIDTH;
    const svgY = ((event.clientY - rect.top) / rect.height) * CALIB_HEIGHT;
    const { viewport } = this._calibViewport;
    return {
      x: viewport.invertX(svgX),
      y: viewport.invertY(svgY),
    };
  }

  _syncVertexInputs(index) {
    const room = this._roomsDraft[this._selectedRoomId];
    const point =
      room && Array.isArray(room.polygon) ? room.polygon[index] : null;
    if (!point) return;
    const inputs = this.shadowRoot.querySelectorAll(
      `[data-vertex-index="${index}"][data-vertex-field]`,
    );
    for (const input of inputs) {
      const field = input.getAttribute("data-vertex-field");
      if (field === "x" || field === "y") {
        input.value = String(point[field] ?? "");
      }
    }
  }

  _syncSensorInputs() {
    const room = this._roomsDraft[this._selectedRoomId];
    if (!room || !Array.isArray(room.sensors)) return;
    const sensor = room.sensors[this._selectedSensorIndex];
    if (!sensor) return;
    const inputs = this.shadowRoot.querySelectorAll(
      `[data-sensor-index="${this._selectedSensorIndex}"][data-sensor-field]`,
    );
    for (const input of inputs) {
      const field = input.getAttribute("data-sensor-field");
      if (field === "x" || field === "y") {
        input.value = String(sensor[field] ?? 0);
      }
    }
  }

  _handlePointerDown(event) {
    if (event.button !== undefined && event.button !== 0) return;
    const target = event.target;
    if (!target || typeof target.closest !== "function") return;
    const pointEl = target.closest("[data-calib-point]");
    const sensorEl = pointEl ? null : target.closest("[data-calib-sensor]");
    if (!pointEl && !sensorEl) return;

    const room = this._roomsDraft[this._selectedRoomId];
    if (!room) return;

    event.preventDefault();
    event.stopPropagation();
    this._suppressCalibClickUntil = Date.now() + 250;
    const frozenViewport = this._calibViewport;

    if (pointEl) {
      const index = Number(pointEl.getAttribute("data-calib-point"));
      if (!Array.isArray(room.polygon) || !room.polygon[index]) return;
      this._drag = {
        type: "point",
        index,
        startX: event.clientX,
        startY: event.clientY,
        moved: false,
        viewport: frozenViewport,
      };
    } else {
      const index = Number(sensorEl.getAttribute("data-calib-sensor"));
      if (!Array.isArray(room.sensors) || !room.sensors[index]) return;
      this._selectedSensorIndex = index;
      this._drag = {
        type: "sensor",
        index,
        startX: event.clientX,
        startY: event.clientY,
        moved: false,
        viewport: frozenViewport,
      };
    }

    this._dragMoveHandler = (moveEvent) => this._handlePointerMove(moveEvent);
    this._dragUpHandler = (upEvent) => this._handlePointerUp(upEvent);
    window.addEventListener("pointermove", this._dragMoveHandler);
    window.addEventListener("pointerup", this._dragUpHandler);
    window.addEventListener("pointercancel", this._dragUpHandler);
  }

  _handlePointerMove(event) {
    if (!this._drag) return;
    const room = this._roomsDraft[this._selectedRoomId];
    if (!room) return;
    const dx = event.clientX - this._drag.startX;
    const dy = event.clientY - this._drag.startY;
    if (Math.hypot(dx, dy) > 2) this._drag.moved = true;
    const world = this._clientToWorld(event);
    if (!world) return;
    const x = Math.round(world.x);
    const y = Math.round(world.y);
    if (this._drag.type === "point") {
      if (Array.isArray(room.polygon) && room.polygon[this._drag.index]) {
        room.polygon[this._drag.index] = { x, y };
      }
    } else if (
      Array.isArray(room.sensors) &&
      room.sensors[this._drag.index]
    ) {
      room.sensors[this._drag.index].x = x;
      room.sensors[this._drag.index].y = y;
    }
    this._markDirty("rooms");
    this._renderCalibrationSvg();
    if (this._drag.type === "sensor") this._syncSensorInputs();
    else if (this._drag.type === "point") this._syncVertexInputs(this._drag.index);
  }

  _handlePointerUp() {
    const drag = this._drag;
    this._drag = null;
    this._removeDragListeners();
    this._suppressCalibClickUntil = Date.now() + 250;
    if (drag && drag.type === "sensor") {
      this._renderRoomsTab();
    } else if (drag && drag.type === "point") {
      if (drag.moved) this._syncVertexInputs(drag.index);
      if (drag.moved) {
        const room = this._roomsDraft[this._selectedRoomId];
        if (room) {
          const label = this.shadowRoot.querySelector(
            ".room-btn.active .small",
          );
          if (label) {
            const pointCount = (room.polygon || []).length;
            const sensorCount = (room.sensors || []).length;
            label.textContent = `${pointCount} pts · ${sensorCount} sensors`;
          }
        }
      }
    }
  }

  _removeDragListeners() {
    if (this._dragMoveHandler) {
      window.removeEventListener("pointermove", this._dragMoveHandler);
      this._dragMoveHandler = null;
    }
    if (this._dragUpHandler) {
      window.removeEventListener("pointerup", this._dragUpHandler);
      window.removeEventListener("pointercancel", this._dragUpHandler);
      this._dragUpHandler = null;
    }
  }

  // ------------------------------------------------------------------
  // Profiles & BLE devices UI
  // ------------------------------------------------------------------
  _discoveredBleByAddress() {
    const discoveredByAddress = new Map();
    for (const device of this._bleDevices || []) {
      const key = String(device.address || "").trim().toUpperCase();
      if (key) discoveredByAddress.set(key, device);
    }
    return discoveredByAddress;
  }

  _profileCardSummaryText(profile, discoveredByAddress) {
    const devices = Array.isArray(profile.devices) ? profile.devices : [];
    const mainDevice = devices.find((device) => device.main);
    let mainLabel = "";
    if (mainDevice) {
      const mainKey = String(mainDevice.address || "").trim().toUpperCase();
      const discovered = discoveredByAddress.get(mainKey);
      mainLabel = (discovered && discovered.name) || mainDevice.name || "";
      if (!mainLabel && isPrivateBleIdentityKey(mainKey)) {
        mainLabel = "Private BLE Device";
      }
      if (!mainLabel) mainLabel = mainDevice.address || "";
    }
    return `${devices.length} device(s) assigned${
      mainDevice ? ` · main: ${mainLabel}` : " · no main device set"
    }`;
  }

  _updateProfileCardSummaries() {
    if (!this._profilesDraft) return;
    const discoveredByAddress = this._discoveredBleByAddress();
    const summaries = this.shadowRoot.querySelectorAll("[data-profile-summary]");
    for (const node of summaries) {
      const index = Number(node.dataset.profileSummary);
      const profile = this._profilesDraft[index];
      if (!profile) continue;
      const text = this._profileCardSummaryText(profile, discoveredByAddress);
      if (node.textContent !== text) node.textContent = text;
    }
  }

  _renderProfilesTab() {
    const pane = this.shadowRoot.querySelector("#stab-profiles");
    if (!pane) return;

    const discoveredByAddress = this._discoveredBleByAddress();
    const profileCards = (this._profilesDraft || [])
      .map((profile, index) => {
        const summary = this._profileCardSummaryText(
          profile,
          discoveredByAddress,
        );
        return `<div class="profile-card">
          <div class="row">
            <input type="color" data-profile-index="${index}" data-profile-field="color" value="${escapeHtml(validHexColor(profile.color) ? profile.color : "#2ec4b6")}" title="Profile color">
            <label class="field grow">Profile name
              <input type="text" data-profile-index="${index}" data-profile-field="name" value="${escapeHtml(profile.name ?? "")}" placeholder="Profile name">
            </label>
            <button class="danger" data-action="delete-profile" data-profile-index="${index}" title="Delete profile">Delete</button>
          </div>
          <div class="muted small profile-card-summary" data-profile-summary="${index}" style="margin-top:6px">${escapeHtml(summary)}</div>
        </div>`;
      })
      .join("");

    pane.innerHTML = `<div class="pane-grid wide-left">
      <div class="stack">
        <div class="card">
          <div class="row between">
            <h3>Profiles</h3>
            <button data-action="add-profile">Add profile</button>
          </div>
          <p class="hint">Assign BLE devices to people. A device belongs to at most one profile. A profile should have one main device; secondary devices carry less weight. Devices using rotating addresses (Apple Watch/iPhone) are resolved through Home Assistant's <strong>Private BLE Device</strong> integration when configured; rename the HA device or config entry for a clean label.</p>
          <div class="profile-list">
            ${profileCards || '<p class="hint">No profiles yet. Add a profile, then assign discovered BLE devices.</p>'}
          </div>
          <div class="actions">
            <button class="primary" data-action="save-profiles">Save profiles</button>
          </div>
        </div>
      </div>
      <div class="stack">
        <div class="card">
          <div class="row between">
            <h3 id="ble-device-heading">Discovered BLE devices</h3>
            <span id="ble-device-count" class="muted small"></span>
          </div>
          <div id="ble-availability-banner" class="banner hidden" role="status"></div>
          <p class="hint">Private BLE Devices show one stable row across address rotations with their HA friendly name and current raw address. Rename the device in Home Assistant (Settings → Devices &amp; Services → Private BLE Device) to control the label used in profiles and radar labels.</p>
          <input type="search" data-filter="ble" placeholder="Filter by address, name, current address, area..." value="${escapeHtml(this._profilesFilter)}" style="margin-bottom:10px">
          <div id="ble-device-list"></div>
        </div>
        <div class="card">
          <h3>Scanner → Area mapping</h3>
          <div id="scanner-list"></div>
          <div class="actions">
            <button class="primary" data-action="save-settings">Save scanner overrides</button>
            <span class="muted small">Saves the General settings too.</span>
          </div>
          <p class="hint">Scanner sources map automatically to HA Areas via the device registry; use the selectors above to override a scanner's room. Overrides are validated against HA Areas when saved.</p>
        </div>
      </div>
    </div>`;

    this._pendingBleRender = false;
    this._pendingScannerRender = false;
    this._updateBleAvailabilityBanner();
    this._renderBleDeviceList();
    this._renderScannerList();
  }

  _updateBleAvailabilityBanner() {
    const el = this.shadowRoot.querySelector("#ble-availability-banner");
    if (!el) return;
    if (this._bleAvailable === false) {
      el.textContent = `BLE presence unavailable: ${
        this._bleError ||
        "Home Assistant 2026.10+ Bluetooth advertisement callback API is required."
      }`;
      el.classList.remove("hidden");
    } else {
      el.textContent = "";
      el.classList.add("hidden");
    }
  }

  _parseOverridesText(text) {
    try {
      const parsed = JSON.parse(String(text ?? "").trim() || "{}");
      if (
        parsed === null ||
        typeof parsed !== "object" ||
        Array.isArray(parsed)
      ) {
        return null;
      }
      const overrides = {};
      for (const [key, value] of Object.entries(parsed)) {
        if (typeof value !== "string") return null;
        const cleanKey = String(key).trim();
        const cleanValue = value.trim();
        if (!cleanKey || !cleanValue) return null;
        overrides[cleanKey] = cleanValue;
      }
      return overrides;
    } catch (_) {
      return null;
    }
  }

  _findProfileAssignment(address) {
    const key = String(address || "").trim().toUpperCase();
    for (let index = 0; index < this._profilesDraft.length; index += 1) {
      const profile = this._profilesDraft[index];
      const device = (profile.devices || []).find(
        (item) => String(item.address || "").trim().toUpperCase() === key,
      );
      if (device) return { profileIndex: index, profile, device };
    }
    return null;
  }

  _renderBleDeviceList() {
    const container = this.shadowRoot.querySelector("#ble-device-list");
    if (!container) return;

    const rowsByAddress = new Map();
    for (const device of this._bleDevices || []) {
      const key = String(device.address || "").trim().toUpperCase();
      if (!key) continue;
      rowsByAddress.set(key, { ...device, address: key, missing: false });
    }
    for (const profile of this._profilesDraft || []) {
      for (const assigned of profile.devices || []) {
        const key = String(assigned.address || "").trim().toUpperCase();
        if (!key) continue;
        if (!rowsByAddress.has(key)) {
          const isPrivateAssigned = isPrivateBleIdentityKey(key);
          rowsByAddress.set(key, {
            address: key,
            name: assigned.name || "",
            identity_type: isPrivateAssigned ? "private_ble_device" : null,
            current_address: null,
            rssi: null,
            best_rssi: null,
            seen_count: 0,
            last_seen: null,
            scanners: {},
            area_ids: [],
            area_names: [],
            missing: true,
          });
        }
      }
    }

    const filter = this._profilesFilter.trim().toLowerCase();
    const rows = Array.from(rowsByAddress.values())
      .filter((device) => {
        if (!filter) return true;
        const areas = [
          ...(device.area_names || []),
          ...(device.area_ids || []),
          ...Object.values(device.scanners || {}).flatMap((sighting) => [
            sighting.area_name || "",
            sighting.area_id || "",
          ]),
        ]
          .join(" ")
          .toLowerCase();
        return (
          String(device.address).toLowerCase().includes(filter) ||
          String(device.current_address || "").toLowerCase().includes(filter) ||
          String(device.name || "").toLowerCase().includes(filter) ||
          String(device.identity_type || "").toLowerCase().includes(filter) ||
          areas.includes(filter)
        );
      })
      .sort((a, b) => String(a.address).localeCompare(String(b.address)));

    const countEl = this.shadowRoot.querySelector("#ble-device-count");
    if (countEl) {
      countEl.textContent = `${rows.length} shown / ${(this._bleDevices || []).length} discovered`;
    }

    if (!rows.length) {
      container.innerHTML = `<p class="hint">${
        (this._bleDevices || []).length
          ? "No devices match the filter."
          : "No BLE devices discovered yet. Devices appear after receiving advertisements through Home Assistant's Bluetooth integration (including ESPHome proxies)."
      }</p>`;
      return;
    }

    const optionsFor = (profileIndex, selectedIndex) =>
      [
        `<option value="" ${selectedIndex === -1 ? "selected" : ""}>— unassigned —</option>`,
        ...(this._profilesDraft || []).map(
          (profile, index) =>
            `<option value="${escapeHtml(profile.id)}" ${index === selectedIndex ? "selected" : ""}>${escapeHtml(profile.name || profile.id)}</option>`,
        ),
      ].join("");

    const html = rows
      .map((device) => {
        const assignment = this._findProfileAssignment(device.address);
        const profileIndex = assignment ? assignment.profileIndex : -1;
        const color = assignment && validHexColor(assignment.profile.color)
          ? assignment.profile.color
          : "";
        const areas = [
          ...(device.area_names || []),
          ...(device.area_ids || []).filter(
            (areaId) => !(device.area_names || []).length,
          ),
        ];
        const areaText = areas.length ? areas.join(", ") : "area unknown / unmapped";
        const rssi =
          device.rssi !== null && device.rssi !== undefined
            ? `${Math.round(Number(device.rssi))} dBm`
            : "—";
        const bestRssi =
          device.best_rssi !== null && device.best_rssi !== undefined
            ? `${Math.round(Number(device.best_rssi))} dBm`
            : "—";
        const seenCount = Number(device.seen_count) || 0;
        const scannerTitle = JSON.stringify(device.scanners || {});
        const isPrivateBle =
          String(device.identity_type || "").toLowerCase() === "private_ble_device" ||
          isPrivateBleIdentityKey(device.address);
        const displayName =
          device.name || (isPrivateBle ? "Private BLE Device" : "(unnamed device)");
        const canonicalTitle = `Canonical identity: ${device.address}`;
        const currentAddress = String(device.current_address || "");
        const privateBadge = isPrivateBle
          ? ` <span class="badge" title="${escapeHtml(canonicalTitle)}">Private BLE Device</span>`
          : "";
        const addressBlock = isPrivateBle
          ? `<div class="mono" title="${escapeHtml(canonicalTitle)}">${
              currentAddress
                ? `Current address ${escapeHtml(currentAddress)}`
                : "Current address unavailable"
            }</div>`
          : `<div class="mono">${escapeHtml(device.address)}</div>`;
        return `<div class="ble-device${device.missing ? " missing" : ""}">
          <div>
            <div><strong>${escapeHtml(displayName)}</strong>${privateBadge}</div>
            ${addressBlock}
            <div class="muted small">${escapeHtml(areaText)}${device.missing ? ' · <span class="badge warn">not currently visible</span>' : ""}</div>
            <div class="muted small" title="${escapeHtml(scannerTitle)}">RSSI ${escapeHtml(rssi)} · best ${escapeHtml(bestRssi)} · seen ${seenCount}× · last seen ${escapeHtml(formatAge(device.last_seen))}</div>
          </div>
          <div>
            <label class="field">Assigned profile
              <select data-ble-assign="${escapeHtml(device.address)}" title="${escapeHtml(canonicalTitle)}">
                ${optionsFor(profileIndex, profileIndex)}
              </select>
            </label>
          </div>
          <div>
            <label class="inline small">
              <input type="checkbox" data-ble-main="${escapeHtml(device.address)}" title="${escapeHtml(canonicalTitle)}" ${assignment && assignment.device.main ? "checked" : ""} ${assignment ? "" : "disabled"}>
              Main
            </label>
            ${assignment ? `<div class="small muted" style="margin-top:4px"><span class="profile-color-dot" style="background:${escapeHtml(color)}"></span> ${escapeHtml(assignment.profile.name || assignment.profile.id)}</div>` : ""}
          </div>
        </div>`;
      })
      .join("");

    container.innerHTML = html;
  }

  _findScannerOverrideEntry(source) {
    const overrides = this._settingsDraft.scanner_area_overrides || {};
    const normalized = String(source || "").trim().toUpperCase();
    for (const [key, value] of Object.entries(overrides)) {
      if (String(key).trim().toUpperCase() === normalized) {
        return { key, value };
      }
    }
    return null;
  }

  _renderScannerList() {
    const container = this.shadowRoot.querySelector("#scanner-list");
    if (!container) return;
    const scanners = this._bleScanners || [];
    if (!scanners.length) {
      container.innerHTML = `<p class="hint">No scanner sources observed yet.</p>`;
      return;
    }
    container.innerHTML = scanners
      .map((scanner) => {
        const mapped = Boolean(scanner.area_id);
        const override = this._findScannerOverrideEntry(scanner.source);
        const area = mapped
          ? scanner.area_name
            ? `${scanner.area_name} (${scanner.area_id})`
            : scanner.area_id
          : "unmapped";
        const statusLabel = override
          ? "override"
          : mapped
            ? "auto mapped"
            : "unmapped";
        const statusClass = mapped || override ? "ok" : "warn";
        const selectedOverride = override ? override.value : "";
        let options = (this._areas || [])
          .map(
            (areaOption) =>
              `<option value="${escapeHtml(areaOption.id)}" ${areaOption.id === selectedOverride ? "selected" : ""}>${escapeHtml(areaOption.name)} (${escapeHtml(areaOption.id)})</option>`,
          )
          .join("");
        if (
          selectedOverride &&
          !(this._areas || []).some((areaOption) => areaOption.id === selectedOverride)
        ) {
          options =
            `<option value="${escapeHtml(selectedOverride)}" selected>${escapeHtml(selectedOverride)} (not in loaded area list)</option>` +
            options;
        }
        return `<div class="candidate">
          <div>
            <div class="mono">${escapeHtml(scanner.source)}</div>
            <div class="small">${escapeHtml(area)}</div>
            <span class="badge ${statusClass}">${escapeHtml(statusLabel)}</span>
          </div>
          <label class="field" style="min-width:180px">Scanner area override
            <select data-scanner-override="${escapeHtml(scanner.source)}">
              <option value="__auto__" ${selectedOverride ? "" : "selected"}>Automatic (registry mapping)</option>
              ${options}
            </select>
          </label>
        </div>`;
      })
      .join("");
  }

  // ------------------------------------------------------------------
  // General settings UI
  // ------------------------------------------------------------------
  _renderGeneralTab() {
    const pane = this.shadowRoot.querySelector("#stab-general");
    if (!pane) return;
    const settings = this._settingsDraft || {};
    const numberValue = (value) =>
      value === null || value === undefined ? "" : String(value);
    pane.innerHTML = `<div class="stack">
      <div class="card">
        <h3>MQTT output (stub)</h3>
        <p class="hint">MQTT publishing is not implemented in this version. These settings are persisted for a future release.</p>
        <div class="row">
          <label class="inline">
            <input type="checkbox" data-setting="mqtt_output_enabled" ${settings.mqtt_output_enabled ? "checked" : ""}>
            Enable MQTT output (not implemented yet)
          </label>
        </div>
        <div class="row" style="margin-top:10px">
          <label class="field grow">MQTT topic prefix
            <input type="text" data-setting="mqtt_topic_prefix" value="${escapeHtml(settings.mqtt_topic_prefix ?? "prism")}" placeholder="prism">
          </label>
        </div>
      </div>
      <div class="card">
        <h3>BLE filtering</h3>
        <p class="hint">Filter noisy Bluetooth advertisements. Devices weaker than min RSSI are ignored; devices need at least min seen advertisements to appear; sightings expire after the retention period.</p>
        <p class="hint">Devices configured with Home Assistant's Private BLE Device integration (Apple Watch/iPhone rotating addresses) are resolved to one stable identity using their IRK and current device_tracker <code>current_address</code> attribute. If the tracker is unavailable or has no current address it is not mapped; rename the HA device or config entry for a clean name.</p>
        <div class="row">
          <label class="field grow">Min RSSI (dBm)
            <input type="number" data-setting="ble_min_rssi" value="${escapeHtml(numberValue(settings.ble_min_rssi))}" step="1">
          </label>
          <label class="field grow">Retention (seconds)
            <input type="number" data-setting="ble_retention_seconds" value="${escapeHtml(numberValue(settings.ble_retention_seconds))}" step="1">
          </label>
          <label class="field grow">Min seen count
            <input type="number" data-setting="ble_min_seen" value="${escapeHtml(numberValue(settings.ble_min_seen))}" step="1">
          </label>
        </div>
        <div class="row" style="margin-top:10px">
          <label class="field grow">Scanner → Area overrides (JSON object: scanner source → HA Area ID)
            <textarea data-setting="scanner_area_overrides" placeholder='{"AA:BB:CC:DD:EE:FF": "office"}'>${escapeHtml(this._scannerOverridesText)}</textarea>
          </label>
        </div>
      </div>
      <div>
        <button class="primary" data-action="save-settings">Save settings</button>
      </div>
    </div>`;
  }

  // ------------------------------------------------------------------
  // Event handling
  // ------------------------------------------------------------------
  _handleClick(event) {
    const target = event.target;
    if (!target || typeof target.closest !== "function") return;

    const tabButton = target.closest("[data-tab]");
    if (tabButton) {
      const tab = tabButton.getAttribute("data-tab");
      if (tab && tab !== this._activeTab) {
        this._activeTab = tab;
        this._renderAll();
      }
      return;
    }

    const subtabButton = target.closest("[data-stab]");
    if (subtabButton) {
      const tab = subtabButton.getAttribute("data-stab");
      if (tab && tab !== this._settingsTab) {
        this._settingsTab = tab;
        this._renderAll();
      }
      return;
    }

    const calibSvg = target.closest("#calib-svg");
    const onCalibMarker = target.closest(
      "[data-calib-point], [data-calib-sensor], .calib-sensor, .calib-point",
    );
    if (calibSvg && !onCalibMarker) {
      if (Date.now() < this._suppressCalibClickUntil) return;
      const room = this._roomsDraft[this._selectedRoomId];
      if (!room) return;
      const world = this._clientToWorld(event);
      if (!world) return;
      if (!Array.isArray(room.polygon)) room.polygon = [];
      room.polygon.push({
        x: Math.round(world.x),
        y: Math.round(world.y),
      });
      this._markDirty("rooms");
      this._renderRoomsTab(true);
      return;
    }
    if (onCalibMarker) return;

    const actionEl = target.closest("[data-action]");
    if (!actionEl) return;
    const action = actionEl.getAttribute("data-action");

    switch (action) {
      case "select-room": {
        const roomId = actionEl.getAttribute("data-room-id");
        if (roomId && this._roomsDraft[roomId]) {
          this._selectedRoomId = roomId;
          this._selectedSensorIndex = -1;
          this._normalizeSelectedSensor();
          this._renderRoomsTab();
        }
        break;
      }
      case "add-room": {
        const select = this.shadowRoot.querySelector("#area-to-add");
        const areaId = select ? select.value : "";
        if (!areaId) {
          this._showToast("No HA Area selected", "error");
          break;
        }
        if (this._roomsDraft[areaId]) {
          this._showToast("A room already exists for this HA Area", "error");
          break;
        }
        const area = this._areas.find((item) => item.id === areaId);
        this._roomsDraft[areaId] = {
          name: (area && area.name) || areaId,
          polygon: [],
          sensors: [],
        };
        this._selectedRoomId = areaId;
        this._selectedSensorIndex = -1;
        this._markDirty("rooms");
        this._renderRoomsTab();
        this._showToast(
          "Room added — click the canvas to draw its polygon",
          "success",
        );
        break;
      }
      case "remove-room": {
        if (!this._selectedRoomId) break;
        if (!window.confirm(`Remove room "${this._roomsDraft[this._selectedRoomId]?.name || this._selectedRoomId}"?`)) break;
        delete this._roomsDraft[this._selectedRoomId];
        const ids = Object.keys(this._roomsDraft).sort();
        this._selectedRoomId = ids[0] || "";
        this._selectedSensorIndex = -1;
        this._markDirty("rooms");
        this._renderRoomsTab();
        break;
      }
      case "polygon-undo": {
        const room = this._roomsDraft[this._selectedRoomId];
        if (room && Array.isArray(room.polygon) && room.polygon.length) {
          room.polygon.pop();
          this._markDirty("rooms");
          this._renderRoomsTab();
        }
        break;
      }
      case "polygon-clear": {
        const room = this._roomsDraft[this._selectedRoomId];
        if (room && Array.isArray(room.polygon) && room.polygon.length) {
          room.polygon = [];
          this._markDirty("rooms");
          this._renderRoomsTab();
        }
        break;
      }
      case "fit-calib-view": {
        this._renderCalibrationSvg({ preserveViewport: false });
        break;
      }
      case "remove-vertex": {
        const room = this._roomsDraft[this._selectedRoomId];
        if (!room || !Array.isArray(room.polygon)) break;
        const vertexIndex = Number(actionEl.getAttribute("data-vertex-index"));
        if (
          Number.isInteger(vertexIndex) &&
          vertexIndex >= 0 &&
          vertexIndex < room.polygon.length
        ) {
          room.polygon.splice(vertexIndex, 1);
          this._markDirty("rooms");
          this._renderRoomsTab();
        }
        break;
      }
      case "add-sensor": {
        const room = this._roomsDraft[this._selectedRoomId];
        if (!room) break;
        if (!Array.isArray(room.sensors)) room.sensors = [];
        let number = room.sensors.length + 1;
        const ids = new Set(room.sensors.map((sensor) => sensor.id));
        let sensorId = `radar_${number}`;
        while (ids.has(sensorId)) {
          number += 1;
          sensorId = `radar_${number}`;
        }
        let x = 2000;
        let y = 2000;
        if (Array.isArray(room.polygon) && room.polygon.length >= 3) {
          const cx =
            room.polygon.reduce((sum, point) => sum + Number(point.x), 0) /
            room.polygon.length;
          const cy =
            room.polygon.reduce((sum, point) => sum + Number(point.y), 0) /
            room.polygon.length;
          if (Number.isFinite(cx) && Number.isFinite(cy)) {
            x = Math.round(cx);
            y = Math.round(cy);
          }
        }
        const matchingCandidate = this._radarCandidates.find(
          (candidate) => candidate.area_id === this._selectedRoomId,
        );
        room.sensors.push({
          id: sensorId,
          x,
          y,
          rotation_degrees: 0,
          entity_prefix: matchingCandidate
            ? matchingCandidate.entity_prefix
            : "",
          target_count: matchingCandidate
            ? Math.max(1, Math.min(3, matchingCandidate.max_target || 3))
            : 3,
        });
        this._selectedSensorIndex = room.sensors.length - 1;
        this._markDirty("rooms");
        this._renderRoomsTab();
        break;
      }
      case "remove-sensor": {
        const room = this._roomsDraft[this._selectedRoomId];
        if (!room || !Array.isArray(room.sensors)) break;
        const index = Number(actionEl.getAttribute("data-sensor-index"));
        if (!Number.isInteger(index) || !room.sensors[index]) break;
        room.sensors.splice(index, 1);
        if (!room.sensors.length) {
          this._selectedSensorIndex = -1;
        } else {
          if (index < this._selectedSensorIndex) {
            this._selectedSensorIndex -= 1;
          }
          if (this._selectedSensorIndex >= room.sensors.length) {
            this._selectedSensorIndex = room.sensors.length - 1;
          }
        }
        this._markDirty("rooms");
        this._renderRoomsTab();
        break;
      }
      case "select-sensor": {
        if (actionEl.closest("[data-action='remove-sensor']")) break;
        const index = Number(actionEl.getAttribute("data-sensor-index"));
        if (Number.isInteger(index)) {
          this._selectedSensorIndex = index;
          this._renderRoomsTab();
        }
        break;
      }
      case "apply-candidate": {
        const room = this._roomsDraft[this._selectedRoomId];
        const sensor =
          room &&
          Array.isArray(room.sensors) &&
          this._selectedSensorIndex >= 0
            ? room.sensors[this._selectedSensorIndex]
            : null;
        if (!sensor) {
          this._showToast("Select a sensor first", "error");
          break;
        }
        sensor.entity_prefix = actionEl.getAttribute("data-prefix") || "";
        sensor.target_count = Math.max(
          1,
          Math.min(3, Number(actionEl.getAttribute("data-targets")) || 3),
        );
        this._markDirty("rooms");
        this._renderRoomsTab();
        this._showToast("Applied radar prefix to sensor", "success");
        break;
      }
      case "save-rooms": {
        this._saveRooms();
        break;
      }
      case "add-profile": {
        const used = new Set(
          (this._profilesDraft || []).map((profile) => profile.color),
        );
        const color =
          PROFILE_PALETTE.find((candidate) => !used.has(candidate)) ||
          PROFILE_PALETTE[this._profilesDraft.length % PROFILE_PALETTE.length];
        this._profilesDraft.push({
          id: makeId("pf"),
          name: `Profile ${this._profilesDraft.length + 1}`,
          color,
          devices: [],
        });
        this._markDirty("profiles");
        this._renderProfilesTab();
        break;
      }
      case "delete-profile": {
        const index = Number(actionEl.getAttribute("data-profile-index"));
        if (!Number.isInteger(index) || !this._profilesDraft[index]) break;
        if (
          !window.confirm(
            `Delete profile "${this._profilesDraft[index].name || this._profilesDraft[index].id}"?`,
          )
        ) {
          break;
        }
        this._profilesDraft.splice(index, 1);
        this._markDirty("profiles");
        this._renderProfilesTab();
        break;
      }
      case "save-profiles": {
        this._saveProfiles();
        break;
      }
      case "save-settings": {
        this._saveSettings();
        break;
      }
      default:
        break;
    }
  }

  _handleInput(event) {
    const target = event.target;
    if (!target || !target.dataset) return;
    const isTextInput =
      target.tagName === "TEXTAREA" ||
      (target.tagName === "INPUT" &&
        ["text", "number", "search", "color"].includes(target.type));
    if (event.type === "input" && !isTextInput) return;
    if (event.type === "change" && isTextInput) return;

    if (target.dataset.filter === "ble") {
      this._profilesFilter = target.value || "";
      this._renderBleDeviceList();
      return;
    }

    if (target.dataset.scannerOverride) {
      const source = target.dataset.scannerOverride;
      const value = target.value;
      const parsed = this._parseOverridesText(this._scannerOverridesText);
      const current =
        parsed !== null
          ? parsed
          : this._settingsDraft.scanner_area_overrides &&
              typeof this._settingsDraft.scanner_area_overrides === "object"
            ? { ...this._settingsDraft.scanner_area_overrides }
            : {};
      for (const key of Object.keys(current)) {
        if (String(key).trim().toUpperCase() === source.trim().toUpperCase()) {
          delete current[key];
        }
      }
      if (value && value !== "__auto__") {
        current[source] = value;
      }
      this._settingsDraft.scanner_area_overrides = current;
      this._scannerOverridesText = JSON.stringify(current, null, 2);
      this._markDirty("settings");
      this._renderScannerList();
      return;
    }

    if (target.dataset.setting) {
      const field = target.dataset.setting;
      if (field === "scanner_area_overrides") {
        this._scannerOverridesText = target.value;
        const parsed = this._parseOverridesText(target.value);
        // Keep the draft synchronized for valid JSON; invalid text leaves the
        // last valid draft intact and will be reported on save.
        if (parsed !== null) {
          this._settingsDraft.scanner_area_overrides = parsed;
        }
      } else if (target.type === "checkbox") {
        this._settingsDraft[field] = Boolean(target.checked);
      } else if (target.type === "number") {
        const raw = target.value.trim();
        this._settingsDraft[field] = raw === "" ? "" : Number(raw);
      } else {
        this._settingsDraft[field] = target.value;
      }
      this._markDirty("settings");
      return;
    }

    if (target.dataset.roomField) {
      const room = this._roomsDraft[this._selectedRoomId];
      if (room) {
        room[target.dataset.roomField] = target.value;
        this._markDirty("rooms");
        const activeBtn = this.shadowRoot.querySelector(
          ".room-btn.active > span:first-child",
        );
        if (activeBtn) activeBtn.textContent = target.value || this._selectedRoomId;
      }
      return;
    }

    if (target.dataset.profileIndex !== undefined) {
      const index = Number(target.dataset.profileIndex);
      const field = target.dataset.profileField;
      const profile = this._profilesDraft[index];
      if (!profile || !field) return;
      profile[field] = target.value;
      this._markDirty("profiles");
      if (field === "name" || field === "color") {
        this._renderBleDeviceList();
      }
      return;
    }

    if (target.dataset.vertexIndex !== undefined) {
      const index = Number(target.dataset.vertexIndex);
      const field = target.dataset.vertexField;
      const room = this._roomsDraft[this._selectedRoomId];
      const point =
        room && Array.isArray(room.polygon) ? room.polygon[index] : null;
      if (!point || (field !== "x" && field !== "y")) return;
      const raw = target.value.trim();
      point[field] = raw === "" ? "" : Number(raw);
      this._markDirty("rooms");
      this._renderCalibrationSvg();
      return;
    }

    if (target.dataset.sensorField) {
      const index = Number(target.dataset.sensorIndex);
      const field = target.dataset.sensorField;
      const room = this._roomsDraft[this._selectedRoomId];
      const sensor = room && Array.isArray(room.sensors) ? room.sensors[index] : null;
      if (!sensor) return;
      if (["x", "y", "rotation_degrees", "target_count"].includes(field)) {
        const raw = target.value.trim();
        sensor[field] = raw === "" ? "" : Number(raw);
      } else {
        sensor[field] = target.value;
      }
      this._markDirty("rooms");
      if (field === "x" || field === "y" || field === "rotation_degrees") {
        this._renderCalibrationSvg();
      }
      if (field === "id") {
        this._renderCalibrationSvg();
      }
      if (
        field === "id" ||
        field === "entity_prefix" ||
        field === "target_count"
      ) {
        this._updateDetectionUI();
      }
      return;
    }

    if (target.dataset.bleAssign) {
      const address = target.dataset.bleAssign;
      const key = String(address).trim().toUpperCase();
      const profileId = target.value;
      let deviceName = "";
      const discovered = (this._bleDevices || []).find(
        (device) => String(device.address || "").trim().toUpperCase() === key,
      );
      if (discovered) deviceName = discovered.name || "";
      for (const profile of this._profilesDraft) {
        const existingIndex = (profile.devices || []).findIndex(
          (device) => String(device.address || "").trim().toUpperCase() === key,
        );
        if (existingIndex >= 0) {
          const [existing] = profile.devices.splice(existingIndex, 1);
          if (existing.main && profile.devices.length > 0) {
            // Keep a main device in the old profile if one remains.
            profile.devices[0].main = true;
          }
          if (!deviceName && existing.name) deviceName = existing.name;
        }
      }
      const profile = this._profilesDraft.find(
        (item) => item.id === profileId,
      );
      if (profile) {
        if (!Array.isArray(profile.devices)) profile.devices = [];
        const hasMain = profile.devices.some((device) => device.main);
        profile.devices.push({
          address: key,
          name: deviceName,
          main: !hasMain,
        });
      }
      this._markDirty("profiles");
      this._renderProfilesTab();
      return;
    }

    if (target.dataset.bleMain !== undefined) {
      const key = String(target.dataset.bleMain).trim().toUpperCase();
      const checked = Boolean(target.checked);
      for (const profile of this._profilesDraft) {
        const devices = profile.devices || [];
        const targetDevice = devices.find(
          (device) => String(device.address || "").trim().toUpperCase() === key,
        );
        if (!targetDevice) continue;
        if (checked) {
          devices.forEach((device) => {
            device.main =
              String(device.address || "").trim().toUpperCase() === key;
          });
        } else {
          targetDevice.main = false;
          if (
            devices.length > 0 &&
            !devices.some((device) => device.main)
          ) {
            const nextMain = devices.find(
              (device) =>
                String(device.address || "").trim().toUpperCase() !== key,
            );
            if (nextMain) nextMain.main = true;
          }
        }
        break;
      }
      this._markDirty("profiles");
      this._renderProfilesTab();
    }
  }

  // ------------------------------------------------------------------
  // Validation and persistence
  // ------------------------------------------------------------------
  _validateRoomsDraft() {
    const seenRoomIds = new Set();
    for (const [rawRoomId, room] of Object.entries(this._roomsDraft || {})) {
      const roomId = String(rawRoomId).trim();
      if (!roomId) return "Room ID must not be empty";
      if (roomId.length > 255) return `Room ID "${roomId}" must be at most 255 characters`;
      if (seenRoomIds.has(roomId)) {
        return `Duplicate room ID "${roomId}" after trimming whitespace`;
      }
      seenRoomIds.add(roomId);
      const name = String(room?.name || "").trim();
      if (!name) {
        return `Room "${roomId}" needs a name`;
      }
      if (name.length > MAX_ROOM_NAME_LENGTH) {
        return `Room "${name}" name must be at most ${MAX_ROOM_NAME_LENGTH} characters`;
      }
      if (!Array.isArray(room.polygon) || room.polygon.length < 3) {
        return `Room "${name || roomId}" needs a polygon with at least 3 points`;
      }
      if (room.polygon.length > MAX_POLYGON_POINTS) {
        return `Room "${name || roomId}" polygon must have at most ${MAX_POLYGON_POINTS} points`;
      }
      for (const point of room.polygon) {
        const px = finiteNumber(point.x);
        const py = finiteNumber(point.y);
        if (px === null || py === null) {
          return `Room "${name || roomId}" has an invalid polygon point`;
        }
        for (const value of [px, py]) {
          if (Math.abs(value) > MAX_COORDINATE_MM) {
            return `Room "${name || roomId}" polygon coordinates must be between -${MAX_COORDINATE_MM} and ${MAX_COORDINATE_MM} mm`;
          }
        }
      }
      if ((room.sensors || []).length > MAX_SENSORS_PER_ROOM) {
        return `Room "${name || roomId}" may have at most ${MAX_SENSORS_PER_ROOM} sensors`;
      }
      const sensorIds = new Set();
      for (const sensor of room.sensors || []) {
        const id = String(sensor.id || "").trim();
        if (!id) return `Room "${name || roomId}" has a sensor without an ID`;
        if (id.length > MAX_SENSOR_ID_LENGTH) {
          return `Sensor "${id}" ID must be at most ${MAX_SENSOR_ID_LENGTH} characters`;
        }
        if (sensorIds.has(id)) {
          return `Room "${name || roomId}" has duplicate sensor ID "${id}"`;
        }
        sensorIds.add(id);
        const prefix = normalizePrefix(sensor.entity_prefix);
        if (prefix.length > MAX_ENTITY_PREFIX_LENGTH) {
          return `Sensor "${id}" entity prefix must be at most ${MAX_ENTITY_PREFIX_LENGTH} characters`;
        }
        if (!prefix || !/^[a-z0-9_]+$/.test(prefix)) {
          return `Sensor "${id}" needs an entity prefix containing only letters, numbers and underscores`;
        }
        if (![1, 2, 3].includes(Number(sensor.target_count))) {
          return `Sensor "${id}" target count must be 1, 2 or 3`;
        }
        for (const field of ["x", "y"]) {
          const value = finiteNumber(sensor[field]);
          if (value === null) {
            return `Sensor "${id}" has an invalid ${field}`;
          }
          if (Math.abs(value) > MAX_COORDINATE_MM) {
            return `Sensor "${id}" ${field} must be between -${MAX_COORDINATE_MM} and ${MAX_COORDINATE_MM} mm`;
          }
        }
        const rotation = finiteNumber(sensor.rotation_degrees);
        if (rotation === null) {
          return `Sensor "${id}" has an invalid rotation_degrees`;
        }
        if (Math.abs(rotation) > MAX_ROTATION_DEGREES) {
          return `Sensor "${id}" rotation must be between -${MAX_ROTATION_DEGREES} and ${MAX_ROTATION_DEGREES} degrees`;
        }
      }
    }
    return this._cleanRoomsPayload();
  }

  _cleanRoomsPayload() {
    const clean = {};
    for (const [roomId, room] of Object.entries(this._roomsDraft || {})) {
      clean[roomId] = {
        name: String(room.name || "").trim(),
        polygon: (room.polygon || []).map((point) => ({
          x: Number(point.x),
          y: Number(point.y),
        })),
        sensors: (room.sensors || []).map((sensor) => ({
          id: String(sensor.id || "").trim(),
          x: Number(sensor.x),
          y: Number(sensor.y),
          rotation_degrees: Number(sensor.rotation_degrees),
          entity_prefix: normalizePrefix(sensor.entity_prefix),
          target_count: Number(sensor.target_count),
        })),
      };
    }
    return clean;
  }

  _cleanProfilesPayload() {
    const seenAddresses = new Set();
    const profiles = [];
    for (const profile of this._profilesDraft || []) {
      const name = String(profile.name || "").trim();
      if (!name) return { error: "Every profile needs a name" };
      if (name.length > MAX_PROFILE_NAME_LENGTH) {
        return { error: `Profile name must be at most ${MAX_PROFILE_NAME_LENGTH} characters` };
      }
      if (!validHexColor(profile.color)) {
        return { error: `Profile "${name}" needs a valid hex color` };
      }
      if (!profile.id) return { error: `Profile "${name}" is missing an id` };
      if (String(profile.id).length > 100) {
        return { error: `Profile "${name}" id is too long` };
      }
      const devices = [];
      const profileAddresses = new Set();
      let hasMain = false;
      for (const device of profile.devices || []) {
        const address = String(device.address || "").trim().toUpperCase();
        if (!address) return { error: `Profile "${name}" has a device without an address` };
        if (address.length > 64) {
          return { error: `Profile "${name}" has a device address that is too long` };
        }
        if (profileAddresses.has(address)) {
          return { error: `Profile "${name}" has duplicate device ${address}` };
        }
        if (seenAddresses.has(address)) {
          return { error: `BLE device ${address} is assigned to more than one profile` };
        }
        profileAddresses.add(address);
        seenAddresses.add(address);
        const deviceName = String(device.name || "");
        if (deviceName.length > MAX_DEVICE_NAME_LENGTH) {
          return { error: `Device name for ${address} must be at most ${MAX_DEVICE_NAME_LENGTH} characters` };
        }
        let main = Boolean(device.main);
        if (main && hasMain) main = false;
        if (main) hasMain = true;
        devices.push({
          address,
          name: deviceName,
          main,
        });
      }
      profiles.push({
        id: String(profile.id),
        name,
        color: String(profile.color).toLowerCase(),
        devices,
      });
    }
    return { profiles };
  }

  _cleanSettingsPayload() {
    const draft = this._settingsDraft || {};
    let overrides;
    try {
      const parsed = JSON.parse(this._scannerOverridesText || "{}");
      if (
        parsed === null ||
        typeof parsed !== "object" ||
        Array.isArray(parsed)
      ) {
        throw new Error("must be a JSON object");
      }
      overrides = {};
      for (const [key, value] of Object.entries(parsed)) {
        if (!String(key).trim() || typeof value !== "string" || !value.trim()) {
          throw new Error("keys and values must be non-empty strings");
        }
        const cleanKey = String(key).trim();
        const cleanValue = value.trim();
        if (cleanKey.length > 255) {
          throw new Error("scanner source keys must be at most 255 characters");
        }
        if (cleanValue.length > 100) {
          throw new Error("area IDs must be at most 100 characters");
        }
        // Area existence is validated authoritatively by the backend using the
        // live HA area registry (client `_areas` may be stale).
        overrides[cleanKey] = cleanValue;
      }
      if (Object.keys(overrides).length > 500) {
        throw new Error("too many scanner area overrides (max 500)");
      }
    } catch (err) {
      return {
        error: `Scanner area overrides must be a JSON object mapping source to area id: ${this._errorText(err)}`,
      };
    }

    const minRssi = finiteNumber(draft.ble_min_rssi);
    if (minRssi === null || minRssi < -120 || minRssi > 0) {
      return { error: "Min RSSI must be a number between -120 and 0" };
    }
    const retention = finiteNumber(draft.ble_retention_seconds);
    if (retention === null || retention < 10 || retention > 86400) {
      return { error: "BLE retention must be between 10 and 86400 seconds" };
    }
    const minSeen = finiteNumber(draft.ble_min_seen);
    if (
      minSeen === null ||
      !Number.isInteger(minSeen) ||
      minSeen < 1 ||
      minSeen > 1000
    ) {
      return { error: "Min seen count must be an integer between 1 and 1000" };
    }
    const topicPrefix = String(draft.mqtt_topic_prefix ?? "").trim();
    if (!topicPrefix) return { error: "MQTT topic prefix must not be empty" };
    if (topicPrefix.length > MAX_TOPIC_PREFIX_LENGTH) {
      return { error: `MQTT topic prefix must be at most ${MAX_TOPIC_PREFIX_LENGTH} characters` };
    }
    if (/[+#]/.test(topicPrefix)) {
      return { error: "MQTT topic prefix must not contain + or #" };
    }
    return {
      settings: {
        mqtt_output_enabled: Boolean(draft.mqtt_output_enabled),
        mqtt_topic_prefix: topicPrefix,
        ble_min_rssi: minRssi,
        ble_retention_seconds: retention,
        ble_min_seen: minSeen,
        scanner_area_overrides: overrides,
      },
    };
  }

  async _refreshBootstrapAfterSave() {
    if (!this._hass || !this._hass.connection) return;
    try {
      const boot = await this._hass.callWS({ type: "prism/get_bootstrap" });
      this._applyBootstrap(boot);
    } catch (err) {
      console.warn("PRISM bootstrap refresh failed", err);
    }
  }

  async _saveRooms() {
    if (this._saving) return;
    const result = this._validateRoomsDraft();
    if (typeof result === "string") {
      this._showToast(result, "error");
      return;
    }
    this._saving = true;
    try {
      await this._hass.callWS({ type: "prism/save_rooms", rooms: result });
      this._roomsDraftDirty = false;
      this._showToast("Rooms saved", "success");
      await this._refreshBootstrapAfterSave();
    } catch (err) {
      this._showToast(`Save rooms failed: ${this._errorText(err)}`, "error");
    } finally {
      this._saving = false;
      if (
        this._pendingConfigRevision !== null &&
        this._pendingConfigRevision !== this._configRevision
      ) {
        this._pendingConfigRevision = null;
        this._scheduleBootstrapRefresh();
      }
    }
  }

  async _saveProfiles() {
    if (this._saving) return;
    const result = this._cleanProfilesPayload();
    if (result.error) {
      this._showToast(result.error, "error");
      return;
    }
    this._saving = true;
    try {
      await this._hass.callWS({
        type: "prism/save_profiles",
        profiles: result.profiles,
      });
      this._profilesDraftDirty = false;
      this._showToast("Profiles saved", "success");
      await this._refreshBootstrapAfterSave();
    } catch (err) {
      this._showToast(`Save profiles failed: ${this._errorText(err)}`, "error");
    } finally {
      this._saving = false;
      if (
        this._pendingConfigRevision !== null &&
        this._pendingConfigRevision !== this._configRevision
      ) {
        this._pendingConfigRevision = null;
        this._scheduleBootstrapRefresh();
      }
    }
  }

  async _saveSettings() {
    if (this._saving) return;
    const result = this._cleanSettingsPayload();
    if (result.error) {
      this._showToast(result.error, "error");
      return;
    }
    this._saving = true;
    try {
      await this._hass.callWS({
        type: "prism/save_settings",
        settings: result.settings,
      });
      this._settingsDraftDirty = false;
      this._showToast("Settings saved", "success");
      await this._refreshBootstrapAfterSave();
    } catch (err) {
      this._showToast(`Save settings failed: ${this._errorText(err)}`, "error");
    } finally {
      this._saving = false;
      if (
        this._pendingConfigRevision !== null &&
        this._pendingConfigRevision !== this._configRevision
      ) {
        this._pendingConfigRevision = null;
        this._scheduleBootstrapRefresh();
      }
    }
  }
}

if (!customElements.get("prism-panel")) {
  customElements.define("prism-panel", PrismPanel);
}
