"use strict";

window.NexusAtlasRenderer = (() => {
  const palette = ["#e8796e", "#3d9f9a", "#6288d8", "#cf8d4d", "#9c73c9", "#54a978", "#d56d9c", "#668e9c"];
  const constellationPalette = ["#278cb0", "#7855bc", "#299271", "#b58920", "#4585bd", "#bc5f75", "#43a4a2", "#8e9b36"];
  const constellationColor = (item, light) => item.color || constellationPalette[((item.component % constellationPalette.length) + constellationPalette.length) % constellationPalette.length];
  const nodeColor = (item) => item.color || palette[((item.component % palette.length) + palette.length) % palette.length];
  const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
  const glsl = {
    vertex: `attribute vec2 aPosition; attribute vec4 aColor; uniform vec2 uViewport; uniform vec2 uCenter; uniform float uZoom; varying vec4 vColor;
      void main(){ vec2 p=(aPosition-uCenter)*uZoom; gl_Position=vec4(p.x/(uViewport.x*0.5),p.y/(uViewport.y*0.5),0.0,1.0); vColor=aColor; }`,
    nodeVertex: `attribute vec2 aPosition; attribute vec4 aColor; attribute float aSize; uniform vec2 uViewport; uniform vec2 uCenter; uniform float uZoom; uniform float uPixelRatio; uniform float uMinPointSize; uniform float uDegreeFloor; varying vec4 vColor;
      void main(){ vec2 p=(aPosition-uCenter)*uZoom; gl_Position=vec4(p.x/(uViewport.x*0.5),p.y/(uViewport.y*0.5),0.0,1.0); gl_PointSize=clamp(max(aSize*uZoom,uMinPointSize+aSize*uDegreeFloor),uMinPointSize,36.0)*uPixelRatio; vColor=aColor; }`,
    lineFragment: `precision mediump float; varying vec4 vColor; void main(){ gl_FragColor=vColor; }`,
    nodeFragment: `precision mediump float; varying vec4 vColor; void main(){ float d=length(gl_PointCoord-vec2(0.5)); if(d>0.5) discard; float edge=1.0-smoothstep(0.43,0.5,d); float glow=1.0-smoothstep(0.0,0.72,d); vec3 center=mix(vColor.rgb,vec3(1.0),0.34); vec3 rim=mix(vColor.rgb,vec3(0.0),0.12); gl_FragColor=vec4(mix(rim,center,glow),vColor.a*edge); }`,
  };

  function compile(gl, type, source) {
    const shader = gl.createShader(type);
    if (!shader) throw new Error("WebGL não criou um shader.");
    gl.shaderSource(shader, source); gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      const message = gl.getShaderInfoLog(shader) || "Shader inválido."; gl.deleteShader(shader); throw new Error(message);
    }
    return shader;
  }

  function program(gl, vertex, fragment) {
    const value = gl.createProgram();
    if (!value) throw new Error("WebGL não criou um programa.");
    gl.attachShader(value, compile(gl, gl.VERTEX_SHADER, vertex));
    gl.attachShader(value, compile(gl, gl.FRAGMENT_SHADER, fragment)); gl.linkProgram(value);
    if (!gl.getProgramParameter(value, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(value) || "Programa WebGL inválido.");
    return {value, position: gl.getAttribLocation(value, "aPosition"), color: gl.getAttribLocation(value, "aColor"),
      size: gl.getAttribLocation(value, "aSize"), viewport: gl.getUniformLocation(value, "uViewport"),
      center: gl.getUniformLocation(value, "uCenter"), zoom: gl.getUniformLocation(value, "uZoom"),
      pixelRatio: gl.getUniformLocation(value, "uPixelRatio"), minPointSize: gl.getUniformLocation(value, "uMinPointSize"), degreeFloor: gl.getUniformLocation(value, "uDegreeFloor")};
  }

  function rgb(hex) {
    const value = Number.parseInt(hex.slice(1), 16);
    return [((value >> 16) & 255) / 255, ((value >> 8) & 255) / 255, (value & 255) / 255];
  }

  function packedLine(buffer, x, y, color, alpha) { buffer.push(x, y, color[0], color[1], color[2], alpha); }
  function packedPoint(buffer, x, y, color, alpha, size) { buffer.push(x, y, color[0], color[1], color[2], alpha, size); }

  function mount(canvas, labelsCanvas, minimap, onSelect, onEdgeSelect = () => {}) {
    // The renderer draws on demand; retain the frame between browser compositions.
    const bubbleCanvas = document.createElement("canvas");
    bubbleCanvas.setAttribute("aria-hidden", "true"); bubbleCanvas.className = "atlas-bubbles";
    Object.assign(bubbleCanvas.style, {position: "absolute", inset: "0", width: "100%", height: "100%", zIndex: "0", pointerEvents: "none"});
    canvas.parentElement.insertBefore(bubbleCanvas, canvas);
    const bubbleContext = bubbleCanvas.getContext("2d", {alpha: false});
    const gl = canvas.getContext("webgl", {antialias: true, alpha: true, depth: false,
      preserveDrawingBuffer: true, powerPreference: "high-performance"});
    const fallback = !gl ? canvas.getContext("2d", {alpha: true}) : null;
    let edgeProgram = null, nodeProgram = null;
    let edgeBuffer = null, replayBuffer = null, nodeBuffer = null, haloBuffer = null;
    if (gl) {
      edgeProgram = program(gl, glsl.vertex, glsl.lineFragment);
      nodeProgram = program(gl, glsl.nodeVertex, glsl.nodeFragment);
      edgeBuffer = gl.createBuffer(); replayBuffer = gl.createBuffer(); nodeBuffer = gl.createBuffer(); haloBuffer = gl.createBuffer();
      gl.enable(gl.BLEND); gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.disable(gl.DEPTH_TEST);
    }
    const labelContext = labelsCanvas.getContext("2d", {alpha: true}), miniContext = minimap.getContext("2d", {alpha: true});
    const minimapBase = document.createElement("canvas"), miniBaseContext = minimapBase.getContext("2d", {alpha: true});
    let graph = {nodes: [], edges: []}, indexById = new Map(), edgeIndices = [], edgeEvidence = [], edgeKinds = [], edgeOffsets = [], renderEdges = [], labelRanked = [], labelsVisible = true;
    let active = new Uint8Array(0), dimmed = null, highlighted = new Set(), selectedId = null, hoveredId = null;
    let multiSelected = new Set(), pinned = new Set();
    let spatial = new Map(), scheduled = 0, disposed = false, animation = null, pointer = null, lastFrameAt = 0;
    let minimapDirty = true, minimapBounds = null, dragHandler = null;
    let nodeScale = 1, edgeOpacity = 1, lightTheme = true, constellation = false;
    let bubbleWorker = null, bubbleBusy = false, bubbleGeneration = 0, bubbleLastRequest = -Infinity, bubblePaths = [], bubbleTimer = 0;
    let drawSubmitMs = 0, lastInteractionMs = 0, benchmarkUntil = 0;
    let bufferBytes = {nodes: 0, edges: 0, arrows: 0};
    let waveTime = 0, waveLastFrame = 0, waveEnergy = [], previousPositions = [];
    const reducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    const frameTimes = [], drawTimes = [], cellSize = 80;
    const camera = {x: 0, y: 0, zoom: 1};

    function requestDraw() { if (!disposed && !scheduled) scheduled = requestAnimationFrame(draw); }

    function resize() {
      const width = Math.max(1, canvas.clientWidth), height = Math.max(1, canvas.clientHeight);
      const pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
      if (canvas.width !== Math.round(width * pixelRatio) || canvas.height !== Math.round(height * pixelRatio)) {
        canvas.width = Math.round(width * pixelRatio); canvas.height = Math.round(height * pixelRatio);
      }
      labelsCanvas.width = canvas.width; labelsCanvas.height = canvas.height;
      bubbleCanvas.width = canvas.width; bubbleCanvas.height = canvas.height;
      labelsCanvas.style.width = `${width}px`; labelsCanvas.style.height = `${height}px`;
      labelContext?.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
      const miniWidth = Math.max(1, minimap.clientWidth || 170), miniHeight = Math.max(1, minimap.clientHeight || 100);
      const miniPixelWidth = Math.round(miniWidth * pixelRatio), miniPixelHeight = Math.round(miniHeight * pixelRatio);
      if (minimap.width !== miniPixelWidth || minimap.height !== miniPixelHeight) {
        minimap.width = miniPixelWidth; minimap.height = miniPixelHeight; minimapDirty = true;
      }
      if (minimapBase.width !== miniPixelWidth || minimapBase.height !== miniPixelHeight) {
        minimapBase.width = miniPixelWidth; minimapBase.height = miniPixelHeight; minimapDirty = true;
      }
      miniContext?.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
      if (gl) gl.viewport(0, 0, canvas.width, canvas.height);
      requestDraw();
    }

    function rebuildSpatial() {
      spatial = new Map();
      for (let index = 0; index < graph.nodes.length; index++) {
        const item = graph.nodes[index], key = `${Math.floor(item.x / cellSize)},${Math.floor(item.y / cellSize)}`;
        let bucket = spatial.get(key); if (!bucket) spatial.set(key, bucket = []); bucket.push(index);
      }
    }

    function upload(buffer, data) {
      if (!gl || !buffer) return;
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(data), gl.STATIC_DRAW);
    }

    function edgeControl(index, a, b) {
      const dx = b.x - a.x, dy = b.y - a.y, distance = Math.max(1, Math.hypot(dx, dy));
      // In universe view even a single connection bends, with curvature that
      // adapts as its endpoints move. Multiplex offsets still separate edges.
      const direction = edgeIndices[index][0] <= edgeIndices[index][1] ? 1 : -1;
      const bend = !constellation && edgeIndices.length <= 20_000 ? Math.min(distance * 0.2, 55) * direction : 0;
      const offset = bend + (edgeOffsets[index] || 0) * 32;
      return [(a.x + b.x) / 2 - dy / distance * offset,
              (a.y + b.y) / 2 + dx / distance * offset];
    }

    function edgePoint(a, b, control, t, index) {
      const u = 1 - t;
      let x = u*u*a.x + 2*u*t*control[0] + t*t*b.x;
      let y = u*u*a.y + 2*u*t*control[1] + t*t*b.y;
      if (!constellation && edgeIndices.length <= 2000 && !reducedMotion?.matches) {
        const dx = b.x - a.x, dy = b.y - a.y, distance = Math.hypot(dx, dy) || 1;
        const amplitude = Math.min(distance * .04, 4) + (waveEnergy[index] || 0);
        const ripple = Math.sin(Math.PI * t) * Math.sin(t * Math.PI * 2 - waveTime * 1.5 + index * 0.7) * amplitude;
        x -= dy / distance * ripple; y += dx / distance * ripple;
      }
      return [x, y];
    }

    function edgeColor(kind, item) {
      if (constellation) return lightTheme ? "#657080" : "#aab4c0";
      const colors = lightTheme ? {requires: "#855d7c", explicit: "#49769a", contains: "#518268", supports: "#806b32", shared_terms: "#687181"} :
        {requires: "#d7abd0", explicit: "#90bfe3", contains: "#99d4b5", supports: "#e6ca8a", shared_terms: "#b4bac5"};
      return colors[kind] || (lightTheme ? "#625583" : palette[item.component % palette.length]);
    }

    function rebuildBuffers() {
      const normalLines = [], replayLines = [], points = [], halos = [];
      const focusId = hoveredId || selectedId, focusIndex = indexById.get(focusId);
      const neighbors = new Set();
      if (focusIndex !== undefined) {
        neighbors.add(focusIndex);
        for (const [source, target] of edgeIndices) {
          if (source === focusIndex) neighbors.add(target);
          if (target === focusIndex) neighbors.add(source);
        }
      }
      for (let index = 0; index < edgeIndices.length; index++) {
        const [source, target] = edgeIndices[index]; if (!active[source] || !active[target]) continue;
        const a = graph.nodes[source], b = graph.nodes[target], exactHighlight = highlighted.has(edgeEvidence[index]);
        const color = rgb(exactHighlight ? "#d5bb7b" : edgeColor(edgeKinds[index], a));
        const targetBuffer = exactHighlight ? replayLines : normalLines;
        const lineAlpha = edgeOpacity * (exactHighlight ? 0.98 : focusIndex === undefined ? (constellation ? 0.48 : 0.46) : (source === focusIndex || target === focusIndex ? 0.85 : 0.18));
        const control = edgeControl(index, a, b);
        const segments = edgeIndices.length <= 20_000 && (!constellation || edgeOffsets[index] || edgeKinds[index] === "shared_terms") ? 12 : 1;
        for (let segment = 0; segment < segments; segment++) {
          if (edgeKinds[index] === "shared_terms" && segments > 1 && segment % 2) continue;
          const from = edgePoint(a, b, control, segment / segments, index), to = edgePoint(a, b, control, (segment + 1) / segments, index);
          packedLine(targetBuffer, from[0], from[1], color, lineAlpha);
          packedLine(targetBuffer, to[0], to[1], color, lineAlpha);
        }
      }
      for (let index = 0; index < graph.nodes.length; index++) {
        if (!active[index]) continue;
        const item = graph.nodes[index], color = rgb(constellation ? constellationColor(item, lightTheme) : nodeColor(item, lightTheme));
        const alpha = (dimmed && !dimmed.has(item.id)) || (focusIndex !== undefined && !neighbors.has(index)) ? (constellation ? 0.42 : 0.14) : 0.96;
        const size = constellation ? 4 + Math.min(18, Math.log1p(item.degree) * 4) : 3 + Math.min(25, Math.sqrt(item.degree) * 5.5);
        packedPoint(points, item.x, item.y, color, alpha, size * nodeScale);
        if (item.id === selectedId || item.id === hoveredId || multiSelected.has(item.id) || pinned.has(item.id))
          packedPoint(halos, item.x, item.y, rgb(pinned.has(item.id) ? "#e3bd69" : "#c1afea"), 0.35, 18);
      }
      bufferBytes = {nodes: points.length * 4, edges: (normalLines.length + replayLines.length) * 4, arrows: 0};
      upload(edgeBuffer, normalLines); upload(replayBuffer, replayLines);
      upload(nodeBuffer, points); upload(haloBuffer, halos);
      return {nodes: points.length / 7, normalEdges: normalLines.length / 12, replayEdges: replayLines.length / 12,
        haloNodes: halos.length / 7};
    }

    function rebuildHalos() {
      const halos = [], seen = new Set();
      for (const id of [selectedId, hoveredId, ...multiSelected, ...pinned]) {
        if (id === null || seen.has(id)) continue;
        seen.add(id);
        const index = indexById.get(id);
        if (index === undefined || !active[index]) continue;
        const item = graph.nodes[index];
        packedPoint(halos, item.x, item.y, rgb(pinned.has(id) ? "#e3bd69" : "#c1afea"), 0.7, 18);
      }
      upload(haloBuffer, halos); drawCounts.haloNodes = halos.length / 7;
    }

    let drawCounts = rebuildBuffers();

    function bindEdgeProgram(shaderProgram, buffer, vertexCount, mode) {
      if (!gl || !vertexCount) return;
      const stride = 6 * 4; gl.useProgram(shaderProgram.value);
      gl.uniform2f(shaderProgram.viewport, canvas.clientWidth || 1, canvas.clientHeight || 1);
      gl.uniform2f(shaderProgram.center, camera.x, camera.y); gl.uniform1f(shaderProgram.zoom, camera.zoom);
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      gl.enableVertexAttribArray(shaderProgram.position); gl.vertexAttribPointer(shaderProgram.position, 2, gl.FLOAT, false, stride, 0);
      gl.enableVertexAttribArray(shaderProgram.color); gl.vertexAttribPointer(shaderProgram.color, 4, gl.FLOAT, false, stride, 2 * 4);
      gl.drawArrays(mode, 0, vertexCount);
    }

    function bindNodeProgram(buffer, vertexCount) {
      if (!gl || !vertexCount) return;
      const stride = 7 * 4, pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
      gl.useProgram(nodeProgram.value);
      gl.uniform2f(nodeProgram.viewport, canvas.clientWidth || 1, canvas.clientHeight || 1);
      gl.uniform2f(nodeProgram.center, camera.x, camera.y); gl.uniform1f(nodeProgram.zoom, camera.zoom); gl.uniform1f(nodeProgram.pixelRatio, pixelRatio);
      gl.uniform1f(nodeProgram.minPointSize, constellation ? 2.5 : 2);
      gl.uniform1f(nodeProgram.degreeFloor, constellation ? .38 : .12);
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      gl.enableVertexAttribArray(nodeProgram.position); gl.vertexAttribPointer(nodeProgram.position, 2, gl.FLOAT, false, stride, 0);
      gl.enableVertexAttribArray(nodeProgram.color); gl.vertexAttribPointer(nodeProgram.color, 4, gl.FLOAT, false, stride, 2 * 4);
      gl.enableVertexAttribArray(nodeProgram.size); gl.vertexAttribPointer(nodeProgram.size, 1, gl.FLOAT, false, stride, 6 * 4);
      gl.drawArrays(gl.POINTS, 0, vertexCount);
    }

    function drawWebGL() {
      if (!gl) return;
      gl.viewport(0, 0, canvas.width, canvas.height); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
      const visibleEdges = drawCounts.normalEdges + drawCounts.replayEdges;
      const showEdges = edgeIndices.length <= 20_000 || camera.zoom >= 0.18;
      if (showEdges) {
        bindEdgeProgram(edgeProgram, edgeBuffer, drawCounts.normalEdges * 2, gl.LINES);
        bindEdgeProgram(edgeProgram, replayBuffer, drawCounts.replayEdges * 2, gl.LINES);
      }
      const pointCount = drawCounts.nodes;
      bindNodeProgram(nodeBuffer, pointCount); bindNodeProgram(haloBuffer, drawCounts.haloNodes);
    }

    function pointOnScreen(item) {
      return [canvas.clientWidth / 2 + (item.x - camera.x) * camera.zoom,
        canvas.clientHeight / 2 - (item.y - camera.y) * camera.zoom];
    }

    function drawFallback() {
      if (!fallback) return;
      const width = canvas.clientWidth, height = canvas.clientHeight, pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
      fallback.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0); fallback.clearRect(0, 0, width, height);
      const visibleEdges = drawCounts.normalEdges + drawCounts.replayEdges;
      const showEdges = visibleEdges <= 20_000 || camera.zoom >= 0.18;
      const focusIndex = indexById.get(hoveredId || selectedId), neighbors = new Set();
      if (focusIndex !== undefined) {
        neighbors.add(focusIndex);
        for (const [source, target] of edgeIndices) {
          if (source === focusIndex) neighbors.add(target);
          if (target === focusIndex) neighbors.add(source);
        }
      }
      for (let index = 0; showEdges && index < edgeIndices.length; index++) {
        const [source, target] = edgeIndices[index]; if (!active[source] || !active[target]) continue;
        const a = graph.nodes[source], b = graph.nodes[target], [ax, ay] = pointOnScreen(a), [bx, by] = pointOnScreen(b);
        fallback.strokeStyle = highlighted.has(edgeEvidence[index]) ? "#d5bb7b" : edgeColor(edgeKinds[index], a);
        fallback.fillStyle = fallback.strokeStyle;
        fallback.globalAlpha = edgeOpacity * (highlighted.has(edgeEvidence[index]) ? 0.95 : focusIndex === undefined ? (constellation ? 0.48 : 0.46) : (source === focusIndex || target === focusIndex ? 0.85 : 0.18)); fallback.lineWidth = 1;
        const control = edgeControl(index, a, b);
        fallback.setLineDash(edgeKinds[index] === "shared_terms" ? [4, 4] : []);
        fallback.beginPath(); fallback.moveTo(ax, ay);
        const segments = edgeIndices.length <= 20_000 && (!constellation || edgeOffsets[index]) ? 12 : 1;
        for (let part = 1; part <= segments; part++) {
          const [x, y] = edgePoint(a, b, control, part / segments, index), [sx, sy] = pointOnScreen({x, y});
          fallback.lineTo(sx, sy);
        }
        fallback.stroke(); fallback.setLineDash([]);
      }
      fallback.globalAlpha = 1;
      for (let index = 0; index < graph.nodes.length; index++) {
        if (!active[index]) continue;
        const item = graph.nodes[index], [x, y] = pointOnScreen(item), size = 4 + Math.min(18, Math.log1p(item.degree) * 4), radius = constellation ? clamp(Math.max(size * camera.zoom, 2.5 + size * .38) * nodeScale / 2, 1.25, 12) : clamp((1.5 + Math.min(13, Math.sqrt(item.degree) * 2.8)) * camera.zoom * nodeScale, 1.5, 14);
        fallback.globalAlpha = (dimmed && !dimmed.has(item.id)) || (focusIndex !== undefined && !neighbors.has(index)) ? (constellation ? 0.42 : 0.14) : 0.96;
        const color = constellation ? constellationColor(item, lightTheme) : nodeColor(item, lightTheme);
        const gradient = fallback.createRadialGradient(x - radius * .28, y - radius * .3, radius * .06, x, y, radius);
        gradient.addColorStop(0, "#ffffff"); gradient.addColorStop(.28, color); gradient.addColorStop(1, lightTheme ? color : "#17242d");
        fallback.fillStyle = gradient; fallback.beginPath(); fallback.arc(x, y, radius, 0, Math.PI * 2); fallback.fill();
      }
      fallback.globalAlpha = 1;
    }

    function drawLabels() {
      if (!labelContext) return;
      const width = canvas.clientWidth, height = canvas.clientHeight, pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
      labelContext.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0); labelContext.clearRect(0, 0, width, height);
      if (!labelsVisible && !(constellation && (selectedId || hoveredId))) return;
      if (camera.zoom < 0.25 && !selectedId && !hoveredId && !graph.nodes.some((item) => item.kind === "document")) return;
      if (drawCounts.nodes > 25_000 && camera.zoom < 0.5 && !selectedId && !hoveredId) return;
      const cap = camera.zoom > 2.2 ? 420 : camera.zoom > 1.25 ? 200 : 72, candidates = [];
      for (const index of labelRanked) {
        if (candidates.length >= cap * 4) break;
        if (!active[index]) continue;
        const item = graph.nodes[index], forced = item.id === selectedId || item.id === hoveredId;
        if (!labelsVisible && !forced) continue;
        if (!forced && item.kind === "fragment") continue;
        if (!forced && camera.zoom < 1.2 && item.degree < 2 && item.kind !== "document") continue;
        const [x, y] = pointOnScreen(item); if (x < -120 || x > width + 20 || y < -20 || y > height + 20) continue;
        candidates.push(index);
      }
      for (const forcedId of [selectedId, hoveredId]) {
        const forcedIndex = forcedId === null ? undefined : indexById.get(forcedId);
        if (forcedIndex !== undefined && active[forcedIndex] && !candidates.includes(forcedIndex)) candidates.unshift(forcedIndex);
      }
      const occupied = [];
      labelContext.font = `500 ${clamp(12 * Math.sqrt(camera.zoom), 11, 16)}px "Segoe UI", system-ui, sans-serif`; labelContext.textBaseline = "middle";
      for (const index of candidates) {
        if (occupied.length >= cap) break;
        const item = graph.nodes[index], [x, y] = pointOnScreen(item), text = item.label.length > 36 ? `${item.label.slice(0, 34)}…` : item.label;
        const size = labelContext.measureText(text).width, bounds = [x + 9, y - 10, x + 15 + size, y + 10];
        const forced = item.id === selectedId || item.id === hoveredId;
        if (!forced && occupied.some((box) => !(bounds[2] < box[0] || bounds[0] > box[2] || bounds[3] < box[1] || bounds[1] > box[3]))) continue;
        occupied.push(bounds); labelContext.globalAlpha = dimmed && !dimmed.has(item.id) ? 0.42 : 1;
        labelContext.lineWidth = 3; labelContext.strokeStyle = lightTheme ? "#ffffff" : "#17171a"; labelContext.strokeText(text, x + 11, y);
        labelContext.fillStyle = lightTheme ? "#292a35" : (item.id === selectedId ? "#ffffff" : "#d4d4dc"); labelContext.fillText(text, x + 11, y);
      }
      labelContext.globalAlpha = 1;
    }

    function drawMinimap() {
      if (!miniContext || !miniBaseContext || !graph.nodes.length || !minimapBounds) return;
      const width = minimap.clientWidth, height = minimap.clientHeight, pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
      miniContext.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
      if (minimapDirty) {
        miniBaseContext.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
        miniBaseContext.clearRect(0, 0, width, height); miniBaseContext.fillStyle = "rgba(255,255,255,.96)"; miniBaseContext.fillRect(0, 0, width, height);
        const {minX, minY, maxX, maxY} = minimapBounds;
        const scale = Math.min((width - 16) / Math.max(1, maxX - minX), (height - 16) / Math.max(1, maxY - minY));
        miniBaseContext.fillStyle = "#555a63";
        const stride = Math.max(1, Math.ceil(graph.nodes.length / 12_000));
        for (let index = 0; index < graph.nodes.length; index += stride) {
          const item = graph.nodes[index];
          miniBaseContext.fillStyle = active[index] ? nodeColor(item) : "#d4d4d8";
          miniBaseContext.fillRect(8 + (item.x - minX) * scale, height - 8 - (item.y - minY) * scale, graph.nodes.length > 15_000 ? 1 : 2, graph.nodes.length > 15_000 ? 1 : 2);
        }
        minimapDirty = false;
      }
      miniContext.clearRect(0, 0, width, height); miniContext.drawImage(minimapBase, 0, 0, width, height);
      const {minX, minY, maxX, maxY} = minimapBounds;
      const scale = Math.min((width - 16) / Math.max(1, maxX - minX), (height - 16) / Math.max(1, maxY - minY));
      const centerX = 8 + (camera.x - minX) * scale, centerY = height - 8 - (camera.y - minY) * scale;
      miniContext.strokeStyle = "#e6e7eb"; miniContext.lineWidth = 1;
      miniContext.strokeRect(centerX - width / camera.zoom * scale / 2, centerY - height / camera.zoom * scale / 2, width / camera.zoom * scale, height / camera.zoom * scale);
    }

    function invalidateBubbles() { bubbleGeneration++; bubblePaths = []; bubbleLastRequest = -Infinity; if (bubbleTimer) clearTimeout(bubbleTimer); bubbleTimer = 0; }

    function drawBubbles(now) {
      if (!bubbleContext) return;
      const width = canvas.clientWidth, height = canvas.clientHeight, ratio = Math.min(window.devicePixelRatio || 1, 2);
      bubbleContext.setTransform(ratio, 0, 0, ratio, 0, 0);
      bubbleContext.fillStyle = lightTheme ? "#ffffff" : constellation ? "#191919" : "#17171a";
      bubbleContext.fillRect(0, 0, width, height);
      if (!constellation) return;
      const labeledComponents = new Set();
      for (const path of bubblePaths) {
        bubbleContext.beginPath();
        path.points.forEach(([x, y], index) => { const point = pointOnScreen({x, y}); if (index) bubbleContext.lineTo(...point); else bubbleContext.moveTo(...point); });
        bubbleContext.closePath();
        const color = constellationPalette[((path.component % constellationPalette.length) + constellationPalette.length) % constellationPalette.length];
        bubbleContext.globalAlpha = lightTheme ? .10 : .16; bubbleContext.fillStyle = color; bubbleContext.fill();
        bubbleContext.globalAlpha = .42; bubbleContext.strokeStyle = color; bubbleContext.lineWidth = 1.2; bubbleContext.stroke();
        if (labeledComponents.has(path.component)) continue;
        labeledComponents.add(path.component);
        const [labelX, labelY] = pointOnScreen({x: path.points[0][0], y: path.points[0][1]});
        const label = `Grupo ${path.component + 1}`;
        bubbleContext.font = '600 10px "Segoe UI", system-ui, sans-serif';
        bubbleContext.globalAlpha = .88; bubbleContext.fillStyle = color;
        bubbleContext.fillRect(labelX, labelY - 16, bubbleContext.measureText(label).width + 10, 16);
        bubbleContext.globalAlpha = 1; bubbleContext.fillStyle = "#ffffff"; bubbleContext.fillText(label, labelX + 5, labelY - 5);
      }
      bubbleContext.globalAlpha = 1;
      if (bubbleBusy || now - bubbleLastRequest < 900 || typeof Worker === "undefined") return;
      const grouped = new Map(), scale = Math.min(1, 1000 / Math.max(width, height, 1));
      for (let i = 0; i < graph.nodes.length; i++) {
        if (!active[i]) continue;
        const item = graph.nodes[i], [x, y] = pointOnScreen(item);
        if (x < -20 || y < -20 || x > width + 20 || y > height + 20) continue;
        if (!grouped.has(item.component)) grouped.set(item.component, []);
        grouped.get(item.component).push({x: x * scale, y: y * scale});
      }
      const groups = []; let remaining = 1024, omitted = false;
      for (const [component, members] of [...grouped].sort((a, b) => b[1].length - a[1].length)) {
        if (members.length < 2) continue;
        if (remaining < 2) { omitted = true; continue; }
        const included = members.slice(0, remaining);
        if (included.length < members.length) omitted = true;
        groups.push({component, members: included}); remaining -= included.length;
      }
      const status = document.getElementById("atlas-bubbles-status");
      if (status) { status.hidden = !omitted; status.textContent = omitted ? "Alguns contornos ocultos pelo limite de desempenho." : ""; }
      bubbleLastRequest = now;
      if (!groups.length) { bubblePaths = []; return; }
      if (!bubbleWorker) {
        try { bubbleWorker = new Worker("/atlas-bubbles-worker.js"); }
        catch (_) { return; }
        bubbleWorker.onerror = () => { bubbleBusy = false; bubbleWorker?.terminate(); bubbleWorker = null; };
      }
      const snapshot = {x: camera.x, y: camera.y, zoom: camera.zoom, width, height, scale};
      bubbleWorker.onmessage = ({data}) => {
        bubbleBusy = false;
        if (data.generation !== bubbleGeneration || !constellation) { requestDraw(); return; }
        if (status && data.omitted) { status.hidden = false; status.textContent = "Alguns contornos ocultos pelo limite de desempenho."; }
        bubblePaths = data.paths.map(path => ({component: path.component, points: path.points.map(([x, y]) => [snapshot.x + (x / snapshot.scale - snapshot.width / 2) / snapshot.zoom, snapshot.y - (y / snapshot.scale - snapshot.height / 2) / snapshot.zoom])}));
        requestDraw();
      };
      bubbleBusy = true; bubbleWorker.postMessage({generation: bubbleGeneration, groups});
    }

    function draw(now) {
      scheduled = 0; if (disposed) return;
      const start = performance.now();
      const animateWaves = !constellation && edgeIndices.length > 0 && edgeIndices.length <= 2000 && !reducedMotion?.matches && !document.hidden && !document.getElementById("atlas-view")?.hidden;
      if (animateWaves) {
        const delta = waveLastFrame ? Math.min((now - waveLastFrame) / 1000, .05) : 0;
        waveTime += delta; waveLastFrame = now;
        const damping = Math.exp(-3 * delta);
        waveEnergy = waveEnergy.map(value => value * damping);
        drawCounts = rebuildBuffers(); requestDraw();
      } else waveLastFrame = 0;
      if (animation) {
        const progress = clamp((now - animation.start) / animation.duration, 0, 1), eased = progress * progress * (3 - 2 * progress);
        camera.x = animation.startX + (animation.x - animation.startX) * eased;
        camera.y = animation.startY + (animation.y - animation.startY) * eased;
        camera.zoom = animation.startZoom + (animation.zoom - animation.startZoom) * eased;
        if (progress >= 1) animation = null;
        else requestDraw();
      }
      drawBubbles(now); if (gl) drawWebGL(); else drawFallback();
      drawLabels(); drawMinimap(); drawSubmitMs = performance.now() - start;
      if (benchmarkUntil && now < benchmarkUntil) { drawTimes.push(drawSubmitMs); if (drawTimes.length > 120) drawTimes.shift(); }
      if (lastFrameAt) { frameTimes.push(now - lastFrameAt); if (frameTimes.length > 120) frameTimes.shift(); }
      lastFrameAt = now;
      if (benchmarkUntil && now < benchmarkUntil) requestDraw(); else if (benchmarkUntil) benchmarkUntil = 0;
    }

    function worldPoint(clientX, clientY) {
      const rect = canvas.getBoundingClientRect(), x = clientX - rect.left, y = clientY - rect.top;
      return [camera.x + (x - rect.width / 2) / camera.zoom, camera.y - (y - rect.height / 2) / camera.zoom];
    }

    function pickAt(clientX, clientY) {
      const start = performance.now(), [x, y] = worldPoint(clientX, clientY), radius = 15 / Math.max(camera.zoom, 0.02);
      const ring = Math.ceil(radius / cellSize), cellX = Math.floor(x / cellSize), cellY = Math.floor(y / cellSize);
      let nearest = radius * radius, found = null;
      for (let oy = -ring; oy <= ring; oy++) for (let ox = -ring; ox <= ring; ox++) {
        const bucket = spatial.get(`${cellX + ox},${cellY + oy}`); if (!bucket) continue;
        for (const index of bucket) {
          if (!active[index]) continue;
          const item = graph.nodes[index], dx = item.x - x, dy = item.y - y, distance = dx * dx + dy * dy;
          if (distance <= nearest) { nearest = distance; found = item.id; }
        }
      }
      lastInteractionMs = performance.now() - start; return found;
    }

    function pickEdge(clientX, clientY) {
      // Bounded CPU hit testing; large views retain node navigation and inspector.
      if (edgeIndices.length > 2000) return null;
      const [x, y] = worldPoint(clientX, clientY);
      let nearest = (6 / Math.max(camera.zoom, 0.02)) ** 2, found = null;
      for (let index = 0; index < edgeIndices.length; index++) {
        const [source, target] = edgeIndices[index]; if (!active[source] || !active[target]) continue;
        const a = graph.nodes[source], b = graph.nodes[target], control = edgeControl(index, a, b);
        const segments = !constellation || edgeOffsets[index] ? 12 : 1;
        for (let part = 0; part < segments; part++) {
          const p = edgePoint(a, b, control, part / segments, index), q = edgePoint(a, b, control, (part + 1) / segments, index);
          const dx = q[0] - p[0], dy = q[1] - p[1], length = dx * dx + dy * dy;
          const t = length ? clamp(((x-p[0])*dx + (y-p[1])*dy) / length, 0, 1) : 0;
          const distance = (x-p[0]-t*dx) ** 2 + (y-p[1]-t*dy) ** 2;
          if (distance < nearest) { nearest = distance; found = renderEdges[index]; }
        }
      }
      return found;
    }

    function setCamera(x, y, zoom, animate = true, refreshGeometry = true) {
      const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
      if (!animate || reduce) {
        camera.x = x; camera.y = y; camera.zoom = clamp(zoom, 0.015, 12); animation = null;
        if (refreshGeometry && edgeIndices.length <= 20_000) drawCounts = rebuildBuffers();
        requestDraw(); return;
      }
      animation = {start: performance.now(), duration: 420, x, y, zoom: clamp(zoom, 0.015, 12), startX: camera.x, startY: camera.y, startZoom: camera.zoom}; requestDraw();
    }

    function fit(animate = true, refreshGeometry = true) {
      const visible = graph.nodes.filter((_, index) => active[index]); if (!visible.length) return;
      let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
      for (const item of visible) { minX = Math.min(minX, item.x); minY = Math.min(minY, item.y); maxX = Math.max(maxX, item.x); maxY = Math.max(maxY, item.y); }
      const width = Math.max(140, maxX - minX + 180), height = Math.max(140, maxY - minY + 180);
      setCamera((minX + maxX) / 2, (minY + maxY) / 2, Math.min(canvas.clientWidth / width, canvas.clientHeight / height, 4) * 0.94, animate, refreshGeometry);
    }

    function update(data) {
      invalidateBubbles();
      graph = data; indexById = new Map(graph.nodes.map((item, index) => [item.id, index])); edgeIndices = []; edgeEvidence = []; edgeKinds = []; edgeOffsets = []; renderEdges = [];
      previousPositions = graph.nodes.map(item => [item.x, item.y]); waveEnergy = []; waveLastFrame = 0;
      labelRanked = graph.nodes.map((_, index) => index).sort((a, b) => graph.nodes[b].degree - graph.nodes[a].degree || graph.nodes[a].label.localeCompare(graph.nodes[b].label));
      for (const edge of graph.edges) {
        const source = indexById.get(edge.source), target = indexById.get(edge.target);
        if (source === undefined || target === undefined) continue;
        edgeIndices.push([source, target]); edgeEvidence.push(edge.evidenceId); edgeKinds.push(edge.kind); renderEdges.push(edge);
      }
      // Assign curves by unordered pair; reversing an edge also reverses its
      // perpendicular so that opposite-direction edges remain separated.
      const pairs = new Map();
      edgeIndices.forEach(([source, target], index) => {
        const key = source < target ? source + ":" + target : target + ":" + source;
        if (!pairs.has(key)) pairs.set(key, []);
        pairs.get(key).push(index);
      });
      for (const group of pairs.values()) group.forEach((index, position) => {
        const [source, target] = edgeIndices[index];
        edgeOffsets[index] = (position - (group.length - 1) / 2) * (source <= target ? 1 : -1);
      });
      active = new Uint8Array(graph.nodes.length); active.fill(1); dimmed = null; highlighted.clear(); selectedId = null; hoveredId = null;
      rebuildSpatial();
      if (graph.nodes.length) {
        minimapBounds = graph.nodes.reduce((bounds, item) => ({minX: Math.min(bounds.minX, item.x), minY: Math.min(bounds.minY, item.y), maxX: Math.max(bounds.maxX, item.x), maxY: Math.max(bounds.maxY, item.y)}),
          {minX: Infinity, minY: Infinity, maxX: -Infinity, maxY: -Infinity});
      } else minimapBounds = null;
      minimapDirty = true; fit(false, false); drawCounts = rebuildBuffers(); requestDraw();
    }

    function setVisibleNodeIds(ids) {
      invalidateBubbles();
      active = new Uint8Array(graph.nodes.length);
      if (ids === null) active.fill(1); else for (const id of ids) { const index = indexById.get(id); if (index !== undefined) active[index] = 1; }
      minimapDirty = true; drawCounts = rebuildBuffers(); requestDraw();
    }
    function setDimmedNodeIds(ids) { dimmed = ids; drawCounts = rebuildBuffers(); requestDraw(); }
    function setHighlightedEvidence(ids) { highlighted = ids; drawCounts = rebuildBuffers(); requestDraw(); }
    function select(id, animate = false) {
      selectedId = id; if (graph.nodes.length <= 5000) drawCounts = rebuildBuffers(); else rebuildHalos(); requestDraw(); if (animate && id && indexById.has(id)) focusNode(id, 1.3, animate);
    }
    function focusNode(id, zoom = 1.2, animate = true) { const item = graph.nodes[indexById.get(id)]; if (item) setCamera(item.x, item.y, Math.max(camera.zoom, zoom), animate); }
    function projectNode(id) {
      const item = graph.nodes[indexById.get(id)]; if (!item) return null;
      const [x, y] = pointOnScreen(item), rect = canvas.getBoundingClientRect(); return [rect.left + x, rect.top + y];
    }
    function stats() {
      const nodeCount = graph.nodes.length, edgeCount = edgeIndices.length, pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
      const sorted = frameTimes.slice().sort((a, b) => a - b), sortedDraw = drawTimes.slice().sort((a, b) => a - b);
      return {renderer: gl ? "webgl" : "canvas-fallback", nodes: nodeCount, edges: edgeCount,
        nodeBufferBytes: bufferBytes.nodes, edgeBufferBytes: bufferBytes.edges,
        arrowBufferBytes: bufferBytes.arrows,
        drawSubmitMs, drawAverageMs: drawTimes.length ? drawTimes.reduce((sum, value) => sum + value, 0) / drawTimes.length : 0,
        drawP95Ms: sortedDraw.length ? sortedDraw[Math.floor((sortedDraw.length - 1) * 0.95)] : 0,
        drawMaxMs: drawTimes.length ? Math.max(...drawTimes) : 0,
        lastInteractionMs, frameAverageMs: frameTimes.length ? frameTimes.reduce((sum, value) => sum + value, 0) / frameTimes.length : 0,
        frameP95Ms: sorted.length ? sorted[Math.floor((sorted.length - 1) * 0.95)] : 0, pixelRatio};
    }

    const onWheel = (event) => {
      event.preventDefault(); const [anchorX, anchorY] = worldPoint(event.clientX, event.clientY), factor = event.deltaY < 0 ? 1.16 : 1 / 1.16;
      const nextZoom = clamp(camera.zoom * factor, 0.015, 12), rect = canvas.getBoundingClientRect();
      setCamera(anchorX - (event.clientX - rect.left - rect.width / 2) / nextZoom,
        anchorY + (event.clientY - rect.top - rect.height / 2) / nextZoom, nextZoom, false);
    };
    const onPointerDown = (event) => {
      if (event.button !== 0) return;
      animation = null; const node = pickAt(event.clientX, event.clientY);
      pointer = {id: event.pointerId, x: event.clientX, y: event.clientY, startX: event.clientX, startY: event.clientY, moved: false, node, shift: event.shiftKey, alt: event.altKey};
      canvas.setPointerCapture(event.pointerId);
    };
    const onPointerMove = (event) => {
      if (pointer && pointer.id === event.pointerId) {
        const dx = event.clientX - pointer.x, dy = event.clientY - pointer.y; pointer.x = event.clientX; pointer.y = event.clientY;
        if (Math.hypot(event.clientX - pointer.startX, event.clientY - pointer.startY) > 3) pointer.moved = true;
        if (pointer.moved && pointer.node && dragHandler) { const [x, y] = worldPoint(event.clientX, event.clientY); dragHandler("move", pointer.node, x, y, pointer); }
        else if (pointer.moved) { camera.x -= dx / camera.zoom; camera.y += dy / camera.zoom; requestDraw(); }
        return;
      }
      const next = pickAt(event.clientX, event.clientY);
      const edge = next ? null : pickEdge(event.clientX, event.clientY);
      canvas.title = edge ? ({requires: "Requisito candidato", explicit: "Referência explícita", contains: "Trecho da fonte", supports: "Evidência", shared_terms: "Palavras em comum"}[edge.kind] || "Relação") : "";
      if (next !== hoveredId) { hoveredId = next; canvas.style.cursor = next ? "pointer" : "grab"; if (graph.nodes.length <= 5000) drawCounts = rebuildBuffers(); else rebuildHalos(); requestDraw(); }
    };
    const onPointerUp = (event) => {
      if (!pointer || pointer.id !== event.pointerId) return; const current = pointer; pointer = null;
      if (current.moved && current.node && dragHandler) dragHandler("end", current.node, 0, 0, current);
      else if (!current.moved) { const id = pickAt(event.clientX, event.clientY); if (id) { if (dragHandler) dragHandler("select", id, 0, 0, current); onSelect(id); } else { const edge = pickEdge(event.clientX, event.clientY); if (edge) onEdgeSelect(edge); } }
    };
    const observer = new ResizeObserver(resize); observer.observe(canvas.parentElement || canvas);
    const onVisibilityChange = () => { waveLastFrame = 0; requestDraw(); };
    document.addEventListener?.("visibilitychange", onVisibilityChange);
    reducedMotion?.addEventListener?.("change", onVisibilityChange);
    canvas.addEventListener("wheel", onWheel, {passive: false}); canvas.addEventListener("pointerdown", onPointerDown);
    canvas.addEventListener("pointermove", onPointerMove); canvas.addEventListener("pointerup", onPointerUp); canvas.addEventListener("pointercancel", onPointerUp);
    resize();

    return {
      update, fit, zoomBy: (factor) => setCamera(camera.x, camera.y, camera.zoom * factor, false), select, focusNode,
      setLabelsVisible(value) { labelsVisible = Boolean(value); requestDraw(); },
      setAppearance(options) {
        if (Number.isFinite(options.nodeScale)) nodeScale = clamp(options.nodeScale, 0.5, 2);
        if (Number.isFinite(options.edgeOpacity)) edgeOpacity = clamp(options.edgeOpacity, 0.1, 1);
        if (typeof options.lightTheme === "boolean") lightTheme = options.lightTheme;
        if (typeof options.constellation === "boolean" && constellation !== options.constellation) { constellation = options.constellation; invalidateBubbles(); const status = document.getElementById("atlas-bubbles-status"); if (status) status.hidden = true; }
        drawCounts = rebuildBuffers(); requestDraw();
      },
      setVisibleNodeIds, setDimmedNodeIds, setHighlightedEvidence, projectNode, pickAt, pickEdge, getStats: stats,
      setDragHandler(handler) { dragHandler = handler; },
      setInteractionSets(selected, fixed) { multiSelected = new Set(selected); pinned = new Set(fixed); rebuildHalos(); requestDraw(); },
      refreshPositions() {
        if (!constellation && edgeIndices.length <= 2000 && !reducedMotion?.matches) {
          const movement = graph.nodes.map((item, i) => Math.hypot(item.x - previousPositions[i][0], item.y - previousPositions[i][1]));
          edgeIndices.forEach(([a, b], i) => { waveEnergy[i] = Math.min(18, (waveEnergy[i] || 0) + (movement[a] + movement[b]) * .3); });
        }
        previousPositions = graph.nodes.map(item => [item.x, item.y]);
        rebuildSpatial(); minimapDirty = true; drawCounts = rebuildBuffers(); requestDraw(); if (constellation && !bubbleTimer) bubbleTimer = setTimeout(() => { bubbleTimer = 0; bubbleLastRequest = -Infinity; requestDraw(); }, 950);
      },
      measureFrames(durationMs = 1200) { frameTimes.length = 0; drawTimes.length = 0; benchmarkUntil = performance.now() + clamp(durationMs, 250, 10_000); requestDraw(); return new Promise((resolve) => setTimeout(resolve, clamp(durationMs, 250, 10_000) + 50)); },
      resize,
      destroy() {
        disposed = true; if (scheduled) cancelAnimationFrame(scheduled); observer.disconnect(); if (bubbleTimer) clearTimeout(bubbleTimer); bubbleWorker?.terminate(); bubbleCanvas.remove();
        document.removeEventListener?.("visibilitychange", onVisibilityChange); reducedMotion?.removeEventListener?.("change", onVisibilityChange);
        canvas.removeEventListener("wheel", onWheel); canvas.removeEventListener("pointerdown", onPointerDown); canvas.removeEventListener("pointermove", onPointerMove);
        canvas.removeEventListener("pointerup", onPointerUp); canvas.removeEventListener("pointercancel", onPointerUp);
        if (gl) {
          for (const buffer of [edgeBuffer, replayBuffer, nodeBuffer, haloBuffer]) gl.deleteBuffer(buffer);
          for (const shaderProgram of [edgeProgram, nodeProgram]) gl.deleteProgram(shaderProgram.value);
        }
      },
    };
  }

  return {mount};
})();
