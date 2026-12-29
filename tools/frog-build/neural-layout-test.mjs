import assert from 'node:assert/strict';
import { neuralLayout } from './neural-layout.mjs';

const nodes = ['a', 'b', 'c', 'd', 'isolated'].map(id => ({id}));
const edges = [{source: 'a', target: 'b'}, {source: 'b', target: 'c'}, {source: 'c', target: 'd'}, {source: 'd', target: 'b'}];
const layout = neuralLayout(nodes, edges);
assert.equal(layout.size, nodes.length);
for (const node of layout.values()) {
  assert.ok(Number.isFinite(node.x) && Number.isFinite(node.y));
  assert.equal(node.fx, node.x); assert.equal(node.fy, node.y); assert.equal(node.z, 0); assert.equal(node.fz, 0);
}
assert.ok(Math.hypot(layout.get('isolated').x - layout.get('b').x, layout.get('isolated').y - layout.get('b').y) > 30);
assert.deepEqual([...neuralLayout([...nodes].reverse(), [...edges].reverse())], [...layout]);
assert.equal(neuralLayout([], []).size, 0);
console.log('Neural layout checks passed');
