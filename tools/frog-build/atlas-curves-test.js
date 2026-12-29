"use strict";
const fs = require("fs"), vm = require("vm"), assert = require("assert");
const lines = [];
const context2d = new Proxy({}, {get: (_target, key) => key === "lineTo" ? (...point) => lines.push(point) : () => {}});
let frame;
function canvas() {
  return {clientWidth: 400, clientHeight: 300, style: {}, parentElement: {insertBefore() {}},
    getContext: type => type === "webgl" ? null : context2d,
    getBoundingClientRect: () => ({left: 0, top: 0, width: 400, height: 300}),
    addEventListener() {}, removeEventListener() {}, setAttribute() {}, remove() {}};
}
const context = {window: {devicePixelRatio: 1}, document: {createElement: canvas, getElementById: () => null},
  ResizeObserver: class { observe() {} disconnect() {} }, requestAnimationFrame: fn => (frame = fn, 1),
  cancelAnimationFrame() {}, performance: {now: () => 0}, setTimeout, clearTimeout};
vm.createContext(context);
vm.runInContext(fs.readFileSync("src/nexus/studio/atlas-renderer.js", "utf8"), context);
const renderer = context.window.NexusAtlasRenderer.mount(canvas(), canvas(), canvas(), () => {});
const a = {id: "a", label: "a", x: 0, y: 0, degree: 1, component: 0};
const b = {id: "b", label: "b", x: 200, y: 0, degree: 1, component: 0};
const edge = {source: "a", target: "b", kind: "explicit"};
renderer.update({nodes: [a, b], edges: [edge]});
renderer.setLabelsVisible(false);
function curvedMidpoint() {
  const [ax, ay] = renderer.projectNode("a"), [bx, by] = renderer.projectNode("b");
  // The control offset is 20% of the length; the quadratic midpoint gets half.
  return [(ax + bx) / 2 + (by - ay) * 0.1, (ay + by) / 2 - (bx - ax) * 0.1];
}
assert.strictEqual(renderer.pickEdge(...curvedMidpoint()), edge);
frame(1000); const firstFrame = JSON.stringify(lines); lines.length = 0;
frame(1400); assert.notStrictEqual(JSON.stringify(lines), firstFrame, "the connection moves over time");
b.y = 100; renderer.refreshPositions();
assert.strictEqual(renderer.pickEdge(...curvedMidpoint()), edge, "curve follows a moved endpoint");
renderer.setAppearance({constellation: true});
const [ax, ay] = renderer.projectNode("a"), [bx, by] = renderer.projectNode("b");
assert.strictEqual(renderer.pickEdge((ax + bx) / 2, (ay + by) / 2), edge);
renderer.destroy();
console.log("Atlas curve checks passed");
