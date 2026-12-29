"use strict";

const MAX_NODES = 100_000;
const MAX_EDGES = 500_000;
const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5));

function hash32(value) {
  let hash = 2166136261;
  for (let index = 0; index < value.length; index++) {
    hash ^= value.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  hash ^= hash >>> 16;
  hash = Math.imul(hash, 0x7feb352d);
  hash ^= hash >>> 15;
  hash = Math.imul(hash, 0x846ca68b);
  return (hash ^ (hash >>> 16)) >>> 0;
}

function layout({nodes, edges, priorPositions = [], pinnedIds = [], iterations = 24, style = "organic"}) {
  if (!Array.isArray(nodes) || nodes.length > MAX_NODES || !Array.isArray(edges) || edges.length > MAX_EDGES) {
    throw new Error("O snapshot excede os limites locais de layout.");
  }
  const count = nodes.length;
  const indexById = new Map();
  for (let index = 0; index < count; index++) {
    const id = nodes[index]?.id;
    if (typeof id !== "string" || !id || id.length > 512 || indexById.has(id)) throw new Error("Nó inválido no snapshot.");
    indexById.set(id, index);
  }
  if (edges.some((edge) => !indexById.has(edge?.source) || !indexById.has(edge?.target))) {
    throw new Error("Aresta sem nós válidos.");
  }
  if (!Array.isArray(pinnedIds) || pinnedIds.length > MAX_NODES || pinnedIds.some((id) => typeof id !== "string"))
    throw new Error("Fixações inválidas no snapshot.");
  iterations = Math.max(0, Math.min(80, Number.isInteger(iterations) ? iterations : 24));
  const adjacency = Array.from({length: count}, () => []);
  const edgePairs = new Int32Array(edges.length * 2);
  for (let index = 0; index < edges.length; index++) {
    const source = indexById.get(edges[index].source), target = indexById.get(edges[index].target);
    edgePairs[index * 2] = source;
    edgePairs[index * 2 + 1] = target;
    adjacency[source].push(target);
    if (source !== target) adjacency[target].push(source);
  }

  const components = new Int32Array(count);
  components.fill(-1);
  const groups = [];
  for (let start = 0; start < count; start++) {
    if (components[start] !== -1) continue;
    const groupIndex = groups.length;
    const queue = [start];
    const members = [];
    components[start] = groupIndex;
    for (let cursor = 0; cursor < queue.length; cursor++) {
      const current = queue[cursor];
      members.push(current);
      for (const neighbor of adjacency[current]) {
        if (components[neighbor] !== -1) continue;
        components[neighbor] = groupIndex;
        queue.push(neighbor);
      }
    }
    groups.push(members);
  }

  if (style === "constellation") {
    const clusters = new Map(), orphans = [];
    for (let index = 0; index < count; index++) {
      if (!adjacency[index].length) { orphans.push(index); continue; }
      const group = Number.isInteger(nodes[index].community) ? `community:${nodes[index].community}` : `component:${components[index]}`;
      if (!clusters.has(group)) clusters.set(group, []);
      clusters.get(group).push(index);
    }
    const ordered = [...clusters.entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
    const positions = new Float32Array(count * 2), placed = [];
    let outer = 0;
    ordered.forEach(([key, members], groupIndex) => {
      members.sort((a, b) => adjacency[b].length - adjacency[a].length || nodes[a].id.localeCompare(nodes[b].id));
      const radius = 20 + 13 * Math.sqrt(members.length), phase = hash32(key) / 0x1_0000_0000 * Math.PI * 2;
      let x = 0, y = 0;
      if (groupIndex >= 256) {
        const angle = groupIndex * GOLDEN_ANGLE;
        x = Math.cos(angle) * (outer + radius + 24); y = Math.sin(angle) * (outer + radius + 24);
      } else if (groupIndex) {
        // Bounded packing keeps communities apart while retaining a compact centre.
        let found = false;
        for (let attempt = 0; attempt < 300 && !found; attempt++) {
          const angle = (attempt + groupIndex * 7) * GOLDEN_ANGLE + phase;
          const distance = 25 * Math.sqrt(attempt + groupIndex * 3) + radius;
          x = Math.cos(angle) * distance; y = Math.sin(angle) * distance;
          found = placed.every(p => Math.hypot(x - p.x, y - p.y) >= radius + p.radius + 4);
        }
        if (!found) { const angle = groupIndex * GOLDEN_ANGLE; x = Math.cos(angle) * (outer + radius + 24); y = Math.sin(angle) * (outer + radius + 24); }
      }
      // Checking a bounded set avoids quadratic work for very large snapshots.
      if (placed.length < 256) placed.push({x, y, radius});
      outer = Math.max(outer, Math.hypot(x, y) + radius);
      const positioned = new Set();
      members.forEach((index, local) => {
        const angle = local * GOLDEN_ANGLE + phase, distance = local ? 15 * Math.sqrt(local) : 0;
        const neighbor = adjacency[index].find(other => positioned.has(other));
        const neighborX = neighbor === undefined ? x : positions[neighbor * 2], neighborY = neighbor === undefined ? y : positions[neighbor * 2 + 1];
        positions[index * 2] = x * .65 + neighborX * .35 + Math.cos(angle) * distance;
        positions[index * 2 + 1] = y * .65 + neighborY * .35 + Math.sin(angle) * distance;
        positioned.add(index);
      });
    });
    const ring = Math.max(100, outer + 65, orphans.length * 8 / Math.PI);
    orphans.sort((a, b) => nodes[a].id.localeCompare(nodes[b].id)).forEach((index, i) => {
      const angle = i * Math.PI * 2 / Math.max(1, orphans.length);
      const distance = ring * (.82 + .18 * hash32(nodes[index].id) / 0x1_0000_0000);
      positions[index * 2] = Math.cos(angle) * distance;
      positions[index * 2 + 1] = Math.sin(angle) * distance;
    });
    const prior = new Map(Array.isArray(priorPositions) ? priorPositions.filter(p => Array.isArray(p) && Number.isFinite(p[1]) && Number.isFinite(p[2])).map(p => [p[0], p]) : []);
    for (const id of Array.isArray(pinnedIds) ? pinnedIds : []) {
      const index = indexById.get(id), old = prior.get(id);
      if (index !== undefined && old) { positions[index * 2] = old[1]; positions[index * 2 + 1] = old[2]; }
    }
    return {positions, components, componentCount: groups.length};
  }

  const pinned = new Set(pinnedIds);
  const positions = new Float32Array(count * 2);
  const prior = new Map();
  if (Array.isArray(priorPositions)) {
    for (const entry of priorPositions) {
      if (Array.isArray(entry) && typeof entry[0] === "string" && Number.isFinite(entry[1]) && Number.isFinite(entry[2])) {
        prior.set(entry[0], [entry[1], entry[2]]);
      }
    }
  }
  const centers = groups.map(() => [0, 0]);
  for (let groupIndex = 0; groupIndex < groups.length; groupIndex++) {
    const members = groups[groupIndex], [centerX, centerY] = centers[groupIndex];
    for (let localIndex = 0; localIndex < members.length; localIndex++) {
      const index = members[localIndex], stable = prior.get(nodes[index].id);
      if (stable) {
        positions[index * 2] = stable[0];
        positions[index * 2 + 1] = stable[1];
        continue;
      }
      let neighborX = 0, neighborY = 0, neighborCount = 0;
      for (const neighbor of adjacency[index]) {
        const id = nodes[neighbor].id, old = prior.get(id);
        if (!old) continue;
        neighborX += old[0]; neighborY += old[1]; neighborCount++;
      }
      const angle = hash32(nodes[index].id) / 0x1_0000_0000 * Math.PI * 2 + index * GOLDEN_ANGLE;
      const radius = 30 + 12 * Math.sqrt(index);
      positions[index * 2] = neighborCount ? neighborX / neighborCount + Math.cos(angle) * radius * 0.18 : centerX + Math.cos(angle) * radius;
      positions[index * 2 + 1] = neighborCount ? neighborY / neighborCount + Math.sin(angle) * radius * 0.18 : centerY + Math.sin(angle) * radius;
    }
  }

  const velocityX = new Float32Array(count), velocityY = new Float32Array(count);
  const forceX = new Float32Array(count), forceY = new Float32Array(count);
  const cellSize = 80;
  for (let step = 0; step < iterations; step++) {
    forceX.fill(0); forceY.fill(0);
    const cells = new Map();
    for (let index = 0; index < count; index++) {
      const cellX = Math.floor(positions[index * 2] / cellSize), cellY = Math.floor(positions[index * 2 + 1] / cellSize);
      const key = `${cellX},${cellY}`;
      let bucket = cells.get(key);
      if (!bucket) cells.set(key, bucket = []);
      bucket.push(index);
    }
    for (let index = 0; index < count; index++) {
      const x = positions[index * 2], y = positions[index * 2 + 1];
      const cellX = Math.floor(x / cellSize), cellY = Math.floor(y / cellSize);
      let examined = 0;
      for (let oy = -1; oy <= 1 && examined < 24; oy++) for (let ox = -1; ox <= 1 && examined < 24; ox++) {
        const bucket = cells.get(`${cellX + ox},${cellY + oy}`);
        if (!bucket) continue;
        for (const other of bucket) {
          if (other === index) continue;
          const dx = x - positions[other * 2], dy = y - positions[other * 2 + 1];
          const distanceSquared = dx * dx + dy * dy;
          if (distanceSquared > 1 && distanceSquared < cellSize * cellSize) {
            const amount = 26 / distanceSquared;
            forceX[index] += dx * amount;
            forceY[index] += dy * amount;
          }
          if (++examined >= 24) break;
        }
      }
      const [centerX, centerY] = centers[components[index]];
      forceX[index] += (centerX - x) * 0.00014;
      forceY[index] += (centerY - y) * 0.00014;
    }
    for (let edgeIndex = 0; edgeIndex < edges.length; edgeIndex++) {
      const source = edgePairs[edgeIndex * 2], target = edgePairs[edgeIndex * 2 + 1];
      if (source === target) continue;
      const dx = positions[target * 2] - positions[source * 2], dy = positions[target * 2 + 1] - positions[source * 2 + 1];
      const distance = Math.max(1, Math.hypot(dx, dy));
      const amount = (distance - 78) * 0.0009 / distance;
      forceX[source] += dx * amount; forceY[source] += dy * amount;
      forceX[target] -= dx * amount; forceY[target] -= dy * amount;
    }
    const cooling = 0.72 - 0.34 * (step / Math.max(1, iterations));
    for (let index = 0; index < count; index++) {
      if (pinned.has(nodes[index].id) && prior.has(nodes[index].id)) continue;
      velocityX[index] = Math.max(-6, Math.min(6, (velocityX[index] + forceX[index]) * cooling));
      velocityY[index] = Math.max(-6, Math.min(6, (velocityY[index] + forceY[index]) * cooling));
      positions[index * 2] += velocityX[index];
      positions[index * 2 + 1] += velocityY[index];
    }
    if (step === 0 || (step + 1) % 5 === 0 || step === iterations - 1) {
      self.postMessage({type: "progress", completed: step + 1, total: iterations});
    }
  }
  return {positions, components, componentCount: groups.length};
}

self.onmessage = (event) => {
  if (!event.data || event.data.type !== "layout") return;
  try {
    const result = layout(event.data);
    self.postMessage({type: "complete", ...result}, [result.positions.buffer, result.components.buffer]);
  } catch (error) {
    self.postMessage({type: "error", message: error instanceof Error ? error.message : "Falha no layout."});
  }
};
