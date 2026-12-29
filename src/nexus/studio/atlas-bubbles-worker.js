"use strict";
// G6 uses the same bubblesets-js implementation for its BubbleSets plugin.
importScripts("/bubblesets.vendor.js");

self.onmessage = ({data}) => {
  const {generation, groups} = data;
  const paths = [], chunks = [];
  // Split large communities spatially so a single large set never disappears.
  function split(component, members) {
    if (members.length < 2) return;
    if (members.length <= 48) { chunks.push({component, members}); return; }
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    for (const point of members) { minX = Math.min(minX, point.x); maxX = Math.max(maxX, point.x); minY = Math.min(minY, point.y); maxY = Math.max(maxY, point.y); }
    const axis = maxX - minX >= maxY - minY ? "x" : "y";
    members.sort((a, b) => a[axis] - b[axis]);
    const middle = Math.ceil(members.length / 2);
    split(component, members.slice(0, middle)); split(component, members.slice(middle));
  }
  for (const group of groups) if (Array.isArray(group.members)) split(group.component, group.members);
  for (const group of chunks.slice(0, 128)) {
    try {
      const bubble = new BubbleSets.BubbleSets({pixelGroup: 6, maxRoutingIterations: 40, maxMarchingIterations: 12});
      for (const member of group.members) bubble.pushMember(BubbleSets.circle(member.x, member.y, 9));
      const path = bubble.compute().sample(8).simplify(0).bSplines().simplify(0);
      if (path.points.length >= 3) paths.push({component: group.component, points: path.points.map(point => [point.x, point.y])});
    } catch (_) { /* A failed contour must not prevent the graph from rendering. */ }
  }
  self.postMessage({generation, paths, omitted: chunks.length > 128});
};
