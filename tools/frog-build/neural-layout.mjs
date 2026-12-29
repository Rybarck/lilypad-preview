import { forceSimulation, forceManyBody, forceLink, forceCollide, forceX, forceY } from 'd3-force-3d';

// Component placement and force layout are visual only; they do not create relations.
export function neuralLayout(nodes, edges) {
  const neighbors = new Map(nodes.map(node => [node.id, new Set()]));
  for (const edge of edges) {
    if (!neighbors.has(edge.source) || !neighbors.has(edge.target)) continue;
    neighbors.get(edge.source).add(edge.target);
    neighbors.get(edge.target).add(edge.source);
  }
  const seen = new Set(), components = [];
  for (const id of [...neighbors.keys()].sort()) {
    if (seen.has(id)) continue;
    const group = [id]; seen.add(id);
    for (let i = 0; i < group.length; i++) for (const next of [...neighbors.get(group[i])].sort()) {
      if (!seen.has(next)) { seen.add(next); group.push(next); }
    }
    group.sort(); components.push(group);
  }
  components.sort((a, b) => b.length - a.length || a[0].localeCompare(b[0]));
  const laidOut = [], placed = [];
  let outer = 0;
  components.forEach((group, index) => {
    const groupRadius = 22 + Math.sqrt(group.length) * 19;
    let cx = 0, cy = 0, found = index === 0;
    if (index > 0 && index < 128) for (let attempt = 0; attempt < 200 && !found; attempt++) {
      const angle = (attempt + index * 7) * 2.399963229728653;
      const distance = groupRadius + 22 * Math.sqrt(attempt + index * 3);
      cx = Math.cos(angle) * distance; cy = Math.sin(angle) * distance;
      found = placed.every(item => Math.hypot(cx - item.x, cy - item.y) >= groupRadius + item.radius + 12);
    }
    if (!found) {
      const angle = index * 2.399963229728653, distance = outer + groupRadius + 12;
      cx = Math.cos(angle) * distance; cy = Math.sin(angle) * distance;
    }
    if (index < 128) placed.push({x: cx, y: cy, radius: groupRadius});
    outer = Math.max(outer, Math.hypot(cx, cy) + groupRadius);
    group.forEach((id, position) => {
      const angle = position * 2.399963229728653, radius = Math.sqrt(position) * 14;
      laidOut.push({id, cx, cy, x: cx + Math.cos(angle) * radius, y: cy + Math.sin(angle) * radius});
    });
  });
  // A bounded, synchronous layout avoids a continuously running physics simulation.
  if (laidOut.length > 1 && laidOut.length <= 500 && edges.length <= 2000) {
    const links = edges.filter(e => neighbors.has(e.source) && neighbors.has(e.target))
      .map(e => ({source: e.source, target: e.target})).sort((a, b) => a.source.localeCompare(b.source) || a.target.localeCompare(b.target));
    forceSimulation(laidOut, 2).stop()
      .force('charge', forceManyBody().strength(-110))
      .force('links', forceLink(links).id(node => node.id).distance(48).strength(.3))
      .force('collision', forceCollide(12).iterations(2))
      .force('centerX', forceX(node => node.cx).strength(.09))
      .force('centerY', forceY(node => node.cy).strength(.09))
      .tick(60);
  }
  return new Map(laidOut.map(node => [node.id, {x: node.x, y: node.y, z: 0, fx: node.x, fy: node.y, fz: 0}]));
}
