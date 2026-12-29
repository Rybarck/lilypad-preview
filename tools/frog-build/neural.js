import ForceGraph3D from '3d-force-graph';
import { Color, MOUSE, ShaderMaterial } from 'three';
import { neuralLayout } from './neural-layout.mjs';

window.NexusNeural = function mount(container, onSelect, onEdgeSelect) {
  let selected = null, visible = null, matches = null, neighborIds = new Set(), highlights = new Set(), nodes = [], edges = [], graph, visibleKey = '';
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const clock = {value: 0}, materials = new Map();
  let frame = 0;
  const endpoint = value => typeof value === 'object' ? value.id : value;
  const incident = link => endpoint(link.source) === selected || endpoint(link.target) === selected;
  function neighbors() {
    const result = new Set();
    if (selected) for (const edge of edges) {
      if (edge.source === selected) result.add(edge.target);
      else if (edge.target === selected) result.add(edge.source);
    }
    return result;
  }
  function linkMaterial(link) {
    let material = materials.get(link);
    if (!material) {
      material = new ShaderMaterial({
        uniforms: {time: clock, phase: {value: link.phase}, pulseEnabled: {value: 0}, motion: {value: reduced ? 0 : 1}, base: {value: new Color()}, glow: {value: new Color('#d4fff5')}},
        vertexShader: `
          uniform float time, phase, pulseEnabled, motion;
          varying float signal;
          void main() {
            float cycle = mod(time * .14 + phase, 1.7);
            float flash = (cycle - .85) / .055;
            signal = pulseEnabled * exp(-flash * flash);
            float envelope = sin(uv.x * 3.14159265);
            float wave = sin(uv.x * 17.0 + time * .8 + phase * 8.0)
                       + .55 * sin(uv.x * 29.0 - time * .55 + phase * 13.0);
            vec3 waveAxis = normalize(vec3(sin(phase * 9.0) + .2, cos(phase * 7.0) + .2, 0.0));
            vec3 expanded = position + normal * signal * .48 + waveAxis * wave * envelope * 1.5 * motion;
            gl_Position = projectionMatrix * modelViewMatrix * vec4(expanded, 1.0);
          }`,
        fragmentShader: `
          uniform vec3 base, glow;
          varying float signal;
          void main() { gl_FragColor = vec4(mix(base, glow, signal), .8 + signal * .2); }
        `
      });
      materials.set(link, material);
    }
    const emphasized = highlights.has(link.evidenceId), dimmed = selected && !incident(link);
    material.uniforms.base.value.set(emphasized ? '#a9eadf' : dimmed ? '#273f48' : '#4b8f9b');
    material.uniforms.pulseEnabled.value = reduced || dimmed ? 0 : emphasized || link.pulse ? 1 : 0;
    return material;
  }
  function animate(time) { clock.value = time * .001; frame = requestAnimationFrame(animate); }
  try {
    graph = new ForceGraph3D(container, {controlType: 'orbit', rendererConfig: {antialias: true, alpha: true}})
      .backgroundColor('#07131a').showNavInfo(false).numDimensions(2)
      .nodeLabel(node => { const el = document.createElement('span'); el.textContent = node.label; return el; })
      .nodeRelSize(2).nodeResolution(20)
      .nodeVal(node => 1.5 + Math.min(node.degree || 0, 12) * .25)
      .nodeColor(node => (matches && !matches.has(node.id)) || (selected && node.id !== selected && !neighborIds.has(node.id)) ? '#263c46' : node.id === selected ? '#e9fff9' : node.kind === 'document' ? '#8ad9d0' : '#70a9d1')
      .linkOpacity(.8)
      .linkColor(link => highlights.has(link.evidenceId) ? '#c9fff0' : selected && !incident(link) ? '#273f48' : '#5ca9b6')
      .linkMaterial(linkMaterial)
      .linkWidth(link => highlights.has(link.evidenceId) ? 1 : 0.32)
      .linkResolution(5)
      .linkCurvature(link => link.curvature)
      .linkCurveRotation(0)
      .enableNodeDrag(false)
      .cooldownTicks(0)
      .onNodeClick(node => onSelect(node.id))
      .onLinkClick(link => onEdgeSelect(link.original));
    graph.controls().enableRotate = false;
    graph.controls().mouseButtons.LEFT = MOUSE.PAN;
  } catch (error) {
    container.textContent = 'Visualização Neural indisponível neste navegador. Use outro modo do Atlas.';
    container.classList.add('neural-error');
    return {available: false, show(value) { container.hidden = !value; }, update() {}, setVisible() {}, select() {}, fit() {}, zoom() {}};
  }
  function refreshStyle() { graph.nodeColor(graph.nodeColor()).linkColor(graph.linkColor()).linkWidth(graph.linkWidth()).linkMaterial(graph.linkMaterial()); }
  function applyData() {
    const included = nodes.filter(n => !visible || visible.has(n.id));
    const ids = new Set(included.map(n => n.id));
    const includedEdges = edges.filter(e => ids.has(e.source) && ids.has(e.target));
    const positions = neuralLayout(included, includedEdges);
    const stride = Math.max(3, Math.ceil(includedEdges.length / 120));
    for (const material of materials.values()) material.dispose();
    materials.clear();
    graph.graphData({nodes: included.map(n => ({...n, ...positions.get(n.id)})), links: includedEdges.map((e, index) => ({
      ...e, original: e, pulse: index % stride === 0,
      phase: (index * .61803398875) % 1.7,
      curvature: (index % 2 ? -1 : 1) * (.16 + (index % 4) * .035)
    }))});
    refreshStyle();
  }
  const resize = new ResizeObserver(() => { if (container.clientWidth && container.clientHeight) graph.width(container.clientWidth).height(container.clientHeight); });
  resize.observe(container);
  graph.pauseAnimation();
  return {
    available: true,
    show(value) { container.hidden = !value; if (value) { graph.width(container.clientWidth).height(container.clientHeight); graph.resumeAnimation(); if (!reduced && !frame) frame = requestAnimationFrame(animate); } else { graph.pauseAnimation(); cancelAnimationFrame(frame); frame = 0; } },
    update(data) { nodes = data.nodes; edges = data.edges; visibleKey = ''; applyData(); },
    setVisible(ids, found, active) { const key = ids ? [...ids].sort().join('\u0000') : '*'; visible = ids; matches = found; highlights = active || new Set(); if (key !== visibleKey) { visibleKey = key; applyData(); } else refreshStyle(); },
    select(id, focus) { selected = id; neighborIds = neighbors(); refreshStyle(); if (focus && id) { const n = graph.graphData().nodes.find(item => item.id === id); if (n && Number.isFinite(n.x)) { const camera = graph.cameraPosition(); graph.cameraPosition({x:n.x, y:n.y, z:camera.z}, {x:n.x, y:n.y, z:0}, reduced ? 0 : 800); } } },
    fit() { graph.zoomToFit(reduced ? 0 : 600, 55); },
    zoom(factor) { const camera = graph.cameraPosition(), target = graph.controls().target; graph.cameraPosition({x:target.x + (camera.x-target.x)/factor, y:target.y + (camera.y-target.y)/factor, z:target.z + (camera.z-target.z)/factor}, target, reduced ? 0 : 300); }
  };
};
