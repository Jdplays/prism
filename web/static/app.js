const svg = document.getElementById("room");
const statusEl = document.getElementById("status");
const debugEl = document.getElementById("debug");

const SVG_WIDTH = 960;
const SVG_HEIGHT = 640;
const PADDING = 48;
const SENSOR_FACING_LENGTH_MM = 650;

const NS = "http://www.w3.org/2000/svg";

svg.setAttribute("viewBox", `0 0 ${SVG_WIDTH} ${SVG_HEIGHT}`);

let mapConfig = null;
let latestState = null;
let lastRender = null;

function el(name, attrs = {}) {
  const node = document.createElementNS(NS, name);

  for (const [key, value] of Object.entries(attrs)) {
    if (value !== undefined && value !== null) {
      node.setAttribute(key, value);
    }
  }

  return node;
}

function finiteNumber(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function getSensorRotation(sensor) {
  return finiteNumber(sensor?.rotation_degrees ?? sensor?.rotation_degreees) ?? 0;
}

function normaliseRooms(rawRooms) {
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
    .sort((a, b) => String(a.name || a.id).localeCompare(String(b.name || b.id)));
}

function getRoomBounds(rooms) {
  const points = rooms.flatMap((room) => room.polygon);

  if (points.length === 0) {
    return null;
  }

  const xs = points.map((point) => point.x);
  const ys = points.map((point) => point.y);

  return {
    minX: Math.min(...xs),
    minY: Math.min(...ys),
    maxX: Math.max(...xs),
    maxY: Math.max(...ys),
  };
}

function createViewport(bounds) {
  const width = Math.max(1, bounds.maxX - bounds.minX);
  const height = Math.max(1, bounds.maxY - bounds.minY);
  const scale = Math.min(
    (SVG_WIDTH - PADDING * 2) / width,
    (SVG_HEIGHT - PADDING * 2) / height,
  );

  const renderedWidth = width * scale;
  const renderedHeight = height * scale;
  const offsetX = (SVG_WIDTH - renderedWidth) / 2;
  const offsetY = (SVG_HEIGHT - renderedHeight) / 2;

  return {
    scale,
    mapX: (x) => offsetX + (Number(x) - bounds.minX) * scale,
    mapY: (y) => offsetY + (Number(y) - bounds.minY) * scale,
    offsetX,
    offsetY,
    renderedWidth,
    renderedHeight,
  };
}

function pointString(points, viewport) {
  return points
    .map((point) => `${viewport.mapX(point.x).toFixed(2)},${viewport.mapY(point.y).toFixed(2)}`)
    .join(" ");
}

function makeTitle(text) {
  const title = el("title");
  title.textContent = text;
  return title;
}

function shortTargetID(id) {
  const match = String(id).match(/(\d+)$/);
  return match ? `G${Number(match[1])}` : String(id);
}

function drawRoom(layer, room, viewport) {
  const polygon = el("polygon", {
    class: "room-shape",
    points: pointString(room.polygon, viewport),
  });
  polygon.appendChild(makeTitle(room.name || room.id));
  layer.appendChild(polygon);

  const centroid = room.polygon.reduce(
    (sum, point) => ({ x: sum.x + point.x, y: sum.y + point.y }),
    { x: 0, y: 0 },
  );
  centroid.x /= room.polygon.length;
  centroid.y /= room.polygon.length;

  layer.appendChild(el("text", {
    class: "room-label",
    x: viewport.mapX(centroid.x),
    y: viewport.mapY(centroid.y),
    "text-anchor": "middle",
    "dominant-baseline": "middle",
  })).textContent = room.name || room.id;
}

function drawSensor(layer, room, sensor, viewport) {
  const x = finiteNumber(sensor.x);
  const y = finiteNumber(sensor.y);

  if (x === null || y === null) {
    return null;
  }

  const rotationRadians = getSensorRotation(sensor) * Math.PI / 180;
  const endX = x + Math.sin(rotationRadians) * SENSOR_FACING_LENGTH_MM;
  const endY = y + Math.cos(rotationRadians) * SENSOR_FACING_LENGTH_MM;
  const px = viewport.mapX(x);
  const py = viewport.mapY(y);

  const group = el("g", { class: "sensor" });
  group.appendChild(makeTitle(`${room.name || room.id} / ${sensor.id}`));
  group.appendChild(el("line", {
    class: "sensor-facing",
    x1: px,
    y1: py,
    x2: viewport.mapX(endX),
    y2: viewport.mapY(endY),
  }));
  group.appendChild(el("circle", {
    class: "sensor-dot",
    cx: px,
    cy: py,
    r: 6,
  }));
  group.appendChild(el("text", {
    class: "sensor-label",
    x: px + 10,
    y: py - 10,
  })).textContent = sensor.id;
  layer.appendChild(group);

  return {
    room: room.id,
    id: sensor.id,
    x,
    y,
    svgX: px,
    svgY: py,
  };
}

function drawObservation(layer, observation, viewport) {
  const x = finiteNumber(observation.x);
  const y = finiteNumber(observation.y);

  if (!observation.valid || x === null || y === null) {
    return null;
  }

  const group = el("g", {
    class: observation.in_room ? "observation" : "observation observation-outside",
  });
  const px = viewport.mapX(x);
  const py = viewport.mapY(y);

  group.appendChild(makeTitle(
    `${observation.id}\nraw ${observation.raw_x}, ${observation.raw_y}\nroom ${observation.in_room || "none"}`,
  ));
  group.appendChild(el("circle", {
    cx: px,
    cy: py,
    r: 4,
  }));
  layer.appendChild(group);

  return {
    id: observation.id,
    x,
    y,
    inRoom: observation.in_room || "",
    svgX: px,
    svgY: py,
  };
}

function drawTarget(layer, target, viewport) {
  const x = finiteNumber(target.x);
  const y = finiteNumber(target.y);

  if (x === null || y === null) {
    return null;
  }

  const px = viewport.mapX(x);
  const py = viewport.mapY(y);
  const group = el("g", {
    class: target.in_room ? "target" : "target target-outside",
  });

  group.appendChild(makeTitle(
    `${target.id}\n${Math.round(x)}, ${Math.round(y)}\nroom ${target.in_room || "none"}\nconfidence ${target.confidence}`,
  ));
  group.appendChild(el("circle", {
    class: "target-halo",
    cx: px,
    cy: py,
    r: 13,
  }));
  group.appendChild(el("circle", {
    class: "target-dot",
    cx: px,
    cy: py,
    r: 7,
  }));
  group.appendChild(el("text", {
    class: "target-label",
    x: px + 14,
    y: py + 5,
  })).textContent = shortTargetID(target.id);
  layer.appendChild(group);

  return {
    id: target.id,
    x,
    y,
    inRoom: target.in_room || "",
    observationIDs: target.observation_ids || [],
    svgX: px,
    svgY: py,
  };
}

function clearSvg() {
  while (svg.firstChild) {
    svg.removeChild(svg.firstChild);
  }
}

function render() {
  if (!mapConfig) {
    statusEl.textContent = "Loading map...";
    return;
  }

  const rooms = normaliseRooms(mapConfig);
  const bounds = getRoomBounds(rooms);

  if (!bounds) {
    statusEl.textContent = "No room polygons";
    debugEl.textContent = JSON.stringify({ map: mapConfig, state: latestState }, null, 2);
    clearSvg();
    return;
  }

  const state = latestState || {};
  const targets = Object.values(state.global_targets || {})
    .sort((a, b) => String(a.id).localeCompare(String(b.id)));
  const observations = Object.values(state.observations || {})
    .sort((a, b) => String(a.id).localeCompare(String(b.id)));
  const viewport = createViewport(bounds);

  clearSvg();

  const roomLayer = el("g", { class: "rooms" });
  const sensorLayer = el("g", { class: "sensors" });
  const observationLayer = el("g", { class: "observations" });
  const targetLayer = el("g", { class: "targets" });

  svg.appendChild(roomLayer);
  svg.appendChild(sensorLayer);
  svg.appendChild(observationLayer);
  svg.appendChild(targetLayer);

  const renderedRooms = [];
  const renderedSensors = [];
  const renderedObservations = [];
  const renderedTargets = [];

  for (const room of rooms) {
    drawRoom(roomLayer, room, viewport);
    renderedRooms.push({
      id: room.id,
      name: room.name || room.id,
      points: room.polygon.length,
      sensors: room.sensors.length,
    });

    for (const sensor of room.sensors) {
      const rendered = drawSensor(sensorLayer, room, sensor, viewport);
      if (rendered) renderedSensors.push(rendered);
    }
  }

  for (const observation of observations) {
    const rendered = drawObservation(observationLayer, observation, viewport);
    if (rendered) renderedObservations.push(rendered);
  }

  for (const target of targets) {
    const rendered = drawTarget(targetLayer, target, viewport);
    if (rendered) renderedTargets.push(rendered);
  }

  lastRender = {
    bounds,
    scale: viewport.scale,
    rooms: renderedRooms,
    sensors: renderedSensors,
    observations: renderedObservations,
    targets: renderedTargets,
    updatedAt: state.updated_at || null,
  };

  const outsideTargets = renderedTargets.filter((target) => !target.inRoom).length;
  statusEl.textContent =
    `${rooms.length} rooms | ${renderedSensors.length} sensors | ${renderedTargets.length} global targets` +
    (outsideTargets > 0 ? ` | ${outsideTargets} outside` : "");

  debugEl.textContent = JSON.stringify({ render: lastRender, state }, null, 2);
}

async function fetchMap() {
  const response = await fetch("/api/map", { cache: "no-store" });
  if (!response.ok) throw new Error(`map HTTP ${response.status}`);

  mapConfig = await response.json();
  render();
}

async function fetchState() {
  const response = await fetch("/api/state", { cache: "no-store" });
  if (!response.ok) throw new Error(`state HTTP ${response.status}`);

  latestState = await response.json();
  render();
}

function startEvents() {
  if (!window.EventSource) {
    setInterval(() => fetchState().catch(showError), 500);
    fetchState().catch(showError);
    return;
  }

  const events = new EventSource("/api/events");
  events.onmessage = (event) => {
    try {
      latestState = JSON.parse(event.data);
      render();
    } catch (error) {
      showError(error);
    }
  };
  events.onerror = () => {
    statusEl.textContent = "Live updates disconnected; polling...";
    events.close();
    setInterval(() => fetchState().catch(showError), 500);
    fetchState().catch(showError);
  };
}

function showError(error) {
  statusEl.textContent = `Disconnected: ${error.message}`;
}

fetchMap()
  .then(fetchState)
  .then(startEvents)
  .catch(showError);
