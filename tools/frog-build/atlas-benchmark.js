"use strict";

(() => {
  const $ = (id) => document.getElementById(id);
  const canvas = $("render"), labels = $("labels"), minimap = $("minimap"), results = $("results");
  let renderer = null, latest = null;

  function deterministicGraph(count) {
    const nodes = Array.from({length: count}, (_, index) => ({id: `synthetic-${String(index).padStart(6, "0")}`, label: `Synthetic entity ${String(index + 1).padStart(6, "0")}`}));
    const edges = [], groups = 8, groupSize = count / groups;
    for (let index = 0; index < count; index++) {
      const groupStart = Math.floor(index / groupSize) * groupSize, offset = index - groupStart;
      const next = groupStart + ((offset + 1) % groupSize), skip = groupStart + ((offset + Math.max(2, Math.floor(groupSize / 3))) % groupSize);
      edges.push({source: nodes[index].id, target: nodes[next].id, evidenceId: `synthetic-edge-${edges.length}`});
      edges.push({source: nodes[index].id, target: nodes[skip].id, evidenceId: `synthetic-edge-${edges.length}`});
    }
    return {nodes, edges};
  }

  function layoutIterations(count) {
    if (count <= 250) return 24;
    if (count <= 1_500) return 16;
    if (count <= 10_000) return 8;
    if (count <= 35_000) return 2;
    return 1;
  }

  function runWorker(graph, iterations) {
    return new Promise((resolve, reject) => {
      const worker = new Worker("/src/nexus/studio/atlas-worker.js"), started = performance.now();
      worker.onmessage = (event) => {
        const message = event.data;
        if (message?.type === "progress") { $("status").textContent = `Synthetic layout ${message.completed}/${message.total} · ${graph.nodes.length.toLocaleString()} nodes`; return; }
        worker.terminate();
        if (message?.type === "error") { reject(new Error(message.message || "Layout worker failed.")); return; }
        if (message?.type !== "complete") { reject(new Error("Layout worker returned an invalid result.")); return; }
        graph.nodes.forEach((item, index) => {
          item.x = message.positions[index * 2]; item.y = message.positions[index * 2 + 1];
          item.component = message.components[index]; item.degree = 4;
        });
        resolve({graph, componentCount: message.componentCount, layoutMs: performance.now() - started});
      };
      worker.onerror = () => { worker.terminate(); reject(new Error("Synthetic layout worker failed.")); };
      worker.postMessage({type: "layout", nodes: graph.nodes.map(({id}) => ({id})),
        edges: graph.edges.map(({source, target}) => ({source, target})), priorPositions: [], iterations});
    });
  }

  function readHeap() {
    try { return Number.isFinite(performance.memory?.usedJSHeapSize) ? performance.memory.usedJSHeapSize : null; }
    catch (_) { return null; }
  }

  function percentile(values, fraction) {
    if (!values.length) return 0;
    const ordered = values.slice().sort((a, b) => a - b);
    return ordered[Math.min(ordered.length - 1, Math.floor((ordered.length - 1) * fraction))];
  }

  function formatBytes(value) {
    if (!Number.isFinite(value)) return "unavailable";
    const sign = value < 0 ? "−" : "", units = ["B", "KB", "MB", "GB"]; let size = Math.abs(value), unit = 0;
    while (size >= 1024 && unit < units.length - 1) { size /= 1024; unit++; }
    return `${sign}${size.toFixed(unit ? 1 : 0)} ${units[unit]}`;
  }

  function showMetrics(run) {
    const metrics = [
      ["NODES / EDGES", `${run.nodes.toLocaleString()} / ${run.edges.toLocaleString()}`],
      ["LAYOUT · WORKER", `${run.layoutMs.toFixed(1)} ms · ${run.iterations} passes`],
      ["RENDER PREP · UPLOAD", `${run.renderPrepMs.toFixed(1)} ms`],
      ["FIRST DRAW · MINIMAP INCLUDED", `${run.firstDrawMs.toFixed(2)} ms`],
      ["DRAW SUBMIT · AVG / MAX", `${run.drawAverageMs.toFixed(2)} / ${run.drawMaxMs.toFixed(2)} ms`],
      ["FRAME INTERVAL · AVG / P95", `${run.frameAverageMs.toFixed(2)} / ${run.frameP95Ms.toFixed(2)} ms`],
      ["PICK · P50 / P95", `${run.pickP50Ms.toFixed(4)} / ${run.pickP95Ms.toFixed(4)} ms`],
      ["RENDER BUFFERS · EST.", formatBytes(run.bufferBytes)],
      ["BROWSER HEAP · DELTA", run.heapDeltaBytes === null ? "unavailable" : formatBytes(run.heapDeltaBytes)],
      ["RENDERER / RATIO / PAGE", `${run.renderer} / ${run.pixelRatio}× / ${run.pageVisibility}`],
    ];
    results.replaceChildren();
    for (const [label, value] of metrics) {
      const cell = document.createElement("div"); cell.className = "metric";
      const heading = document.createElement("small"), metric = document.createElement("strong");
      heading.textContent = label; metric.textContent = value; cell.append(heading, metric); results.append(cell);
    }
  }

  async function run() {
    $("run").disabled = true; $("export").disabled = true;
    const count = Number($("size").value), baseHeap = readHeap(), iterations = layoutIterations(count);
    try {
      $("status").textContent = `Generating fixed-seed synthetic graph · ${count.toLocaleString()} nodes …`;
      const graph = deterministicGraph(count);
      $("status").textContent = `Computing layout in worker · ${count.toLocaleString()} nodes, ${graph.edges.length.toLocaleString()} edges …`;
      const laidOut = await runWorker(graph, iterations);
      if (!renderer) renderer = window.NexusAtlasRenderer.mount(canvas, labels, minimap, () => {});
      const renderStart = performance.now(); renderer.update(laidOut.graph);
      const renderPrepMs = performance.now() - renderStart;
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const firstDrawMs = renderer.getStats().drawSubmitMs;
      await renderer.measureFrames(1200);
      const picks = [];
      for (let index = 0; index < 100; index++) {
        const item = graph.nodes[(index * 997) % graph.nodes.length], point = renderer.projectNode(item.id);
        if (!point) continue;
        const start = performance.now(); renderer.pickAt(point[0], point[1]); picks.push(performance.now() - start);
      }
      const stats = renderer.getStats(), endHeap = readHeap();
      latest = {synthetic: true, generatedAt: new Date().toISOString(), seed: "fixed-index-v1", nodes: count, edges: graph.edges.length,
        componentCount: laidOut.componentCount, iterations, layoutMs: laidOut.layoutMs, renderPrepMs, firstDrawMs,
        drawAverageMs: stats.drawAverageMs, drawMaxMs: stats.drawMaxMs, frameAverageMs: stats.frameAverageMs, frameP95Ms: stats.frameP95Ms,
        pickP50Ms: percentile(picks, 0.5), pickP95Ms: percentile(picks, 0.95),
        bufferBytes: stats.nodeBufferBytes + stats.edgeBufferBytes + stats.arrowBufferBytes,
        heapDeltaBytes: baseHeap === null || endHeap === null ? null : endHeap - baseHeap,
        renderer: stats.renderer, pixelRatio: stats.pixelRatio, pageVisibility: document.visibilityState,
        measurementNotes: ["Frame intervals are browser measurements.", "Draw submit is CPU-side WebGL submission, not GPU completion.",
          "Buffer memory is estimated from renderer attributes; browser heap delta is exposed by this browser only.",
          "Frame intervals vary with browser tab visibility and host scheduling.",
          "All generated labels and relations are synthetic; no retrieval path is involved."]};
      showMetrics(latest); $("export").disabled = false;
      $("status").textContent = `Completed synthetic run · ${count.toLocaleString()} nodes / ${graph.edges.length.toLocaleString()} edges · ${laidOut.componentCount} connected components.`;
    } catch (error) { $("status").textContent = error.message; }
    finally { $("run").disabled = false; }
  }

  $("run").addEventListener("click", run);
  $("export").addEventListener("click", () => {
    if (!latest) return;
    const file = new Blob([JSON.stringify(latest, null, 2)], {type: "application/json"});
    const link = document.createElement("a"); link.href = URL.createObjectURL(file); link.download = `nexus-atlas-synthetic-${latest.nodes}.json`;
    link.click(); setTimeout(() => URL.revokeObjectURL(link.href), 500);
  });
  window.addEventListener("pagehide", () => renderer?.destroy(), {once: true});
})();
