"use strict";

window.NexusAtlas = (() => {
  const $ = (id) => document.getElementById(id);
  const renderer = window.NexusAtlasRenderer?.mount($("atlas-render"), $("atlas-labels"), $("atlas-minimap"), (id) => selectNode(id), (edge) => selectEdge(edge));
  const darkTheme = $("atlas-dark-theme");
  const physics = renderer ? new window.GraphPhysicsController(renderer) : null;
  let neural = null, neuralPriorPaused = false;
  const state = {
    mode: "universe", nodes: [], edges: [], nodeById: new Map(), adjacency: new Map(), directedAdjacency: new Map(), componentCount: 0,
    selected: null, focused: null, pathEdgeIds: new Set(), positionCache: new Map(), constellationCache: new Map(), worker: null,
    componentFilter: "all", searchTerm: "", truncated: false,
    inspectorCollapsed: false, data: null, folderRequest: null, priorPaused: false, priorLabels: true,
  };
  const palette = ["#7357c8", "#3189bc", "#2e9ea8", "#5b67c9", "#9463c6", "#3579a7", "#477dbf", "#8b6abe"];
  const element = (tag, value, className) => {
    const item = document.createElement(tag);
    if (value !== undefined) item.textContent = String(value);
    if (className) item.className = className;
    return item;
  };

  function setStatus(text) { const status = $("atlas-count"); if (status) status.textContent = text; }
  function setLayoutStatus(text) { const status = $("atlas-layout-state"); if (status) status.textContent = text; }
  function clear() {
    state.worker?.terminate(); state.worker = null; physics?.setGraph({nodes: [], edges: []});
    state.positionCache.clear(); state.constellationCache.clear(); state.nodes = []; state.edges = []; state.nodeById.clear(); state.adjacency.clear(); state.directedAdjacency.clear();
    state.componentCount = 0; state.selected = null; state.focused = null; state.pathEdgeIds.clear();
    state.truncated = false;
    state.data = null;
    renderer?.update({nodes: [], edges: []});
    neural?.update({nodes: [], edges: []});
    $("atlas-items").replaceChildren(); $("atlas-detail").replaceChildren();
    $("atlas-inspector-title").textContent = "Itens do mapa";
    $("atlas-empty").hidden = true; $("atlas-component-filter").replaceChildren(new Option("Todos os grupos", "all"));
    $("atlas-focus-anchor").replaceChildren(new Option("Selecione um item…", ""));
    $("atlas-path-target").replaceChildren(new Option("Opcional", ""));
    setStatus("Mapa indisponível"); $("atlas-index-count").textContent = "0";
  }

  function error(message) {
    clear(); $("atlas-empty").textContent = message; $("atlas-empty").hidden = false;
  }

  function defaultIterations(nodeCount) {
    if (nodeCount <= 250) return 24;
    if (nodeCount <= 1_500) return 16;
    if (nodeCount <= 10_000) return 8;
    if (nodeCount <= 35_000) return 2;
    return 1;
  }

  function makeGraph(data) {
    if (!data || !Array.isArray(data.documents) || data.documents.length > 20 ||
        !Array.isArray(data.explicit_links) || data.explicit_links.length > 100 ||
        !Array.isArray(data.unresolved_references) || data.unresolved_references.length > 100)
      throw new Error("Resposta do Atlas inválida ou acima do limite local.");
    const nodes = new Map(), edges = [], incoming = new Map();
    for (const doc of data.documents) {
      if (typeof doc?.node_id !== "string" || typeof doc.name !== "string" ||
          typeof doc.revision_id !== "string" || !Number.isInteger(doc.chunks) || !Number.isInteger(doc.bytes)) continue;
      const id = "doc:" + doc.node_id;
      nodes.set(id, {id, label: doc.name, kind: "document", document: doc, component: -1, degree: 0, x: 0, y: 0});
      incoming.set(id, new Set());
    }
    for (const link of data.explicit_links) {
      const source = "doc:" + link?.source_id, target = "doc:" + link?.target_id;
      if (!nodes.has(source) || !nodes.has(target) || typeof link.span?.evidence_id !== "string" ||
          typeof link.reference !== "string" || typeof link.text !== "string" || typeof link.document !== "string") continue;
      incoming.get(target).add(source);
      edges.push({source, target, kind: "explicit", evidenceId: link.span.evidence_id, link});
    }
    for (const entity of data.knowledge_graph?.nodes || []) {
      if (typeof entity?.id !== "string" || !Array.isArray(entity.evidence)) continue;
      const id = "entity:" + encodeURIComponent(entity.id);
      nodes.set(id, {id, label: entity.label, kind: "entity", entity, community: entity.community, component: -1, degree: 0, x: 0, y: 0});
      incoming.set(id, new Set());
      for (const evidence of entity.evidence) {
        const source = "doc:" + evidence.document_id;
        if (!nodes.has(source) || !evidence.span?.evidence_id) continue;
        incoming.get(id).add(source);
        edges.push({source, target: id, kind: "knowledge", weight: 1, evidenceId: evidence.span.evidence_id,
                    link: {description: "Menção extraída · candidata", evidence: [evidence]}});
      }
    }
    for (const relation of data.knowledge_graph?.edges || []) {
      const source = "entity:" + encodeURIComponent(relation.source), target = "entity:" + encodeURIComponent(relation.target);
      if (!nodes.has(source) || !nodes.has(target)) continue;
      incoming.get(target).add(source);
      edges.push({source, target, kind: "knowledge", weight: Number.isFinite(relation.relevance) ? relation.relevance : 1, link: relation});
    }
    for (const link of data.unresolved_references || []) {
      const source = "doc:" + link?.source_id;
      if (!nodes.has(source) || typeof link.target !== "string" || !link.target || typeof link.target_key !== "string" ||
          typeof link.span?.evidence_id !== "string" || typeof link.reference !== "string") continue;
      const target = "unresolved:" + encodeURIComponent(link.target_key);
      if (!nodes.has(target)) {
        nodes.set(target, {id: target, label: link.target, kind: "unresolved", component: -1, degree: 0, x: 0, y: 0});
        incoming.set(target, new Set());
      }
      incoming.get(target).add(source);
      edges.push({source, target, kind: "explicit", evidenceId: link.span.evidence_id, link, unresolved: true});
    }
    const neighbors = new Map([...nodes.keys()].map(id => [id, new Set()]));
    for (const edge of edges) { neighbors.get(edge.source)?.add(edge.target); neighbors.get(edge.target)?.add(edge.source); }
    for (const [id, sources] of neighbors) nodes.get(id).degree = sources.size;
    for (const doc of data.documents) {
      const item = nodes.get("doc:" + doc.node_id), counts = new Map();
      for (const entity of data.knowledge_graph?.nodes || []) if (Number.isInteger(entity.community) && entity.evidence.some(e => e.document_id === doc.node_id))
        counts.set(entity.community, (counts.get(entity.community) || 0) + 1);
      if (item && counts.size) item.community = [...counts].sort((a,b) => b[1] - a[1] || a[0] - b[0])[0][0];
    }
    return {nodes: [...nodes.values()], edges, truncated: Boolean(data.explicit_links_truncated || data.unresolved_references_truncated || data.knowledge_graph?.semantic_truncated), sentencesExamined: null};
  }

  function layout(graph, iterations = defaultIterations(graph.nodes.length)) {
    const constellation = state.mode === "constellation";
    const cache = constellation ? state.constellationCache : state.positionCache;
    state.worker?.terminate();
    if (!graph.nodes.length) return Promise.resolve({nodes: graph.nodes, componentCount: 0});
    setLayoutStatus("COMPUTANDO");
    return new Promise((resolve, reject) => {
      let worker;
      try { worker = new Worker("/atlas-worker.js"); }
      catch (_) { reject(new Error("Worker de layout indisponível.")); return; }
      state.worker = worker;
      worker.onmessage = (event) => {
        const message = event.data;
        if (message?.type === "progress") {
          setLayoutStatus(`LAYOUT ${message.completed}/${message.total}`);
          return;
        }
        if (message?.type === "error") {
          worker.terminate(); if (state.worker === worker) state.worker = null;
          reject(new Error(typeof message.message === "string" ? message.message : "Falha no layout."));
          return;
        }
        if (message?.type !== "complete" || !(message.positions instanceof Float32Array) || !(message.components instanceof Int32Array) ||
            message.positions.length !== graph.nodes.length * 2 || message.components.length !== graph.nodes.length) {
          worker.terminate(); if (state.worker === worker) state.worker = null;
          reject(new Error("O worker retornou um layout inválido.")); return;
        }
        graph.nodes.forEach((item, index) => {
          item.x = message.positions[index * 2]; item.y = message.positions[index * 2 + 1]; item.component = Number.isInteger(item.community) ? item.community : message.components[index] + graph.nodes.length;
          cache.set(item.id, [item.x, item.y]);
        });
        worker.terminate(); if (state.worker === worker) state.worker = null;
        resolve({nodes: graph.nodes, componentCount: new Set(graph.nodes.map(item => item.component)).size});
      };
      worker.onerror = () => {
        worker.terminate(); if (state.worker === worker) state.worker = null;
        reject(new Error("Não foi possível calcular o layout no worker."));
      };
      worker.postMessage({type: "layout", style: constellation ? "constellation" : "organic", nodes: graph.nodes.map(({id, community}) => ({id, community})),
        edges: graph.edges.map(({source, target}) => ({source, target})),
        priorPositions: [...cache].map(([id, [x, y]]) => [id, x, y]),
        pinnedIds: physics ? [...physics.pinned] : [], iterations});
    });
  }

  function buildAdjacency() {
    state.adjacency = new Map(state.nodes.map((item) => [item.id, []]));
    state.directedAdjacency = new Map(state.nodes.map((item) => [item.id, []]));
    for (const edge of state.edges) {
      state.adjacency.get(edge.source)?.push({node: edge.target, edge, direction: "out"});
      if (edge.target !== edge.source) state.adjacency.get(edge.target)?.push({node: edge.source, edge, direction: "in"});
      if (edge.kind === "explicit") state.directedAdjacency.get(edge.source)?.push(edge);
    }
  }

  function renderOptions() {
    const components = new Map();
    for (const item of state.nodes) components.set(item.component, (components.get(item.component) || 0) + 1);
    const select = $("atlas-component-filter"), previous = state.componentFilter;
    select.replaceChildren(new Option("Todos os grupos conectados", "all"));
    for (const [component, count] of [...components].sort((a, b) => a[0] - b[0])) {
      const option = new Option(`Grupo ${component + 1} · ${count} itens`, String(component));
      select.add(option);
    }
    select.value = [...select.options].some((option) => option.value === previous) ? previous : "all";
    state.componentFilter = select.value;
    for (const id of ["atlas-focus-anchor", "atlas-path-target"]) {
      const control = $(id), isTarget = id === "atlas-path-target", old = control.value;
      control.replaceChildren(new Option(isTarget ? "Opcional" : "Selecione um item…", ""));
      for (const item of state.nodes) control.add(new Option(item.label, item.id));
      if ([...control.options].some((option) => option.value === old)) control.value = old;
    }
  }

  function filteredNodes() {
    const term = state.searchTerm.toLocaleLowerCase("pt-BR");
    return state.nodes.filter((item) => ($("atlas-show-unresolved").checked || item.kind !== "unresolved") &&
      ($("atlas-show-orphans").checked || (state.adjacency.get(item.id) || []).length > 0) &&
      (state.componentFilter === "all" || item.component === Number(state.componentFilter)) &&
      (!term || item.label.toLocaleLowerCase("pt-BR").includes(term)));
  }

  let lastListStart = -1;
  function renderList() {
    const container = $("atlas-items"), items = filteredNodes();
    const keepScroll = container.scrollTop, rowHeight = 38, overscan = 8, start = Math.max(0, Math.floor(keepScroll / rowHeight) - overscan);
    lastListStart = start;
    const visible = items.slice(start, start + 64);
    const fragment = document.createDocumentFragment();
    if (start > 0) { const spacer = element("div", undefined, "atlas-list-spacer"); spacer.style.height = `${start * rowHeight}px`; spacer.setAttribute("aria-hidden", "true"); fragment.append(spacer); }
    for (const item of visible) {
      const button = element("button", undefined, `atlas-item${state.selected === item.id ? " selected" : ""}`);
      button.type = "button"; button.role = "option"; button.setAttribute("aria-selected", String(state.selected === item.id)); button.dataset.nodeId = item.id;
      const dot = element("span", undefined, `atlas-dot${item.kind === "document" ? " document" : ""}`);
      dot.style.setProperty("--node-color", item.kind === "document" ? "#4e61af" : palette[((item.component % palette.length) + palette.length) % palette.length]);
      const label = element("span", item.label, "atlas-item-label");
      const count = element("small", item.kind === "document" ? "Documento" : item.kind === "fragment" ? "Trecho" : `${item.degree} ${item.degree === 1 ? "relação" : "relações"}`, "atlas-item-degree");
      button.append(dot, label, count); button.addEventListener("click", () => selectNode(item.id, true)); fragment.append(button);
    }
    const after = items.length - start - visible.length;
    if (after > 0) { const spacer = element("div", undefined, "atlas-list-spacer"); spacer.style.height = `${after * rowHeight}px`; spacer.setAttribute("aria-hidden", "true"); fragment.append(spacer); }
    if (!items.length) fragment.append(element("p", state.nodes.length ? "Nenhum item corresponde ao filtro." : "Nenhuma relação candidata foi extraída.", "atlas-list-empty"));
    container.replaceChildren(fragment); container.scrollTop = keepScroll;
    $("atlas-index-count").textContent = `${items.length} / ${state.nodes.length}`;
  }

  function updateVisibleGraph({fit = false} = {}) {
    if (!renderer) return;
    let visible = null;
    if (state.componentFilter !== "all") visible = new Set(state.nodes.filter((item) => item.component === Number(state.componentFilter)).map((item) => item.id));
    if (state.mode === "focus" && state.focused) {
      const depth = Number($("atlas-depth").value), queue = [[state.focused, 0]], found = new Set([state.focused]);
      for (let cursor = 0; cursor < queue.length; cursor++) {
        const [current, level] = queue[cursor];
        if (level >= depth) continue;
        for (const next of state.adjacency.get(current) || []) if (!found.has(next.node)) { found.add(next.node); queue.push([next.node, level + 1]); }
      }
      visible = visible ? new Set([...found].filter((id) => visible.has(id))) : found;
      const anchor = $("atlas-focus-anchor"); if (anchor.value !== state.focused) anchor.value = state.focused;
      $("atlas-path-status").textContent = `${visible.size} itens na vizinhança · profundidade ${depth}`;
    }
    if (!$("atlas-show-unresolved").checked) {
      const existing = new Set(state.nodes.filter(node => node.kind !== "unresolved").map(node => node.id));
      visible = visible ? new Set([...visible].filter(id => existing.has(id))) : existing;
    }
    if (!$("atlas-show-orphans").checked) {
      const connected = new Set(state.nodes.filter(node => (state.adjacency.get(node.id) || []).length).map(node => node.id));
      visible = visible ? new Set([...visible].filter(id => connected.has(id))) : connected;
    }
    renderer.setVisibleNodeIds(visible);
    const matches = state.searchTerm ? new Set(filteredNodes().map((item) => item.id)) : null;
    renderer.setDimmedNodeIds(matches);
    const highlights = new Set(state.pathEdgeIds);
    renderer.setHighlightedEvidence(highlights);
    if (state.mode === "neural") neural?.setVisible(visible, matches, highlights);
    renderList();
    if (fit) { if (state.mode === "neural") neural?.fit(); else renderer.fit(true); }
  }

  function relationCard(edge, direction) {
    const card = element("article", undefined, "atlas-relation-card");
    const source = state.nodeById.get(edge.source)?.label || edge.source;
    const target = state.nodeById.get(edge.target)?.label || edge.target;
    const title = edge.kind === "contains" ? `Trecho de ${source}` : `${source} → ${target}`;
    const head = element("div", undefined, "atlas-relation-head");
    if (edge.kind === "explicit") {
      head.append(element("strong", `${source} → ${target}`), element("span", edge.unresolved ? "Destino pendente" : "Link no documento", "atlas-candidate-badge"));
      card.append(head, element("small", `${edge.link.document} · ${edge.link.reference}`), element("blockquote", edge.link.text));
      const other = direction === "out" ? edge.target : edge.source;
      const button = element("button", "Abrir outro documento", "atlas-inline-link"); button.type = "button";
      button.addEventListener("click", () => selectNode(other, true)); card.append(button); return card;
    }
    if (edge.kind === "knowledge") {
      head.append(element("strong", `${source} ↔ ${target}`), element("span", edge.link.kind === "semantic_similarity" ? "Similaridade · candidata" : "LightRAG · candidata", "atlas-candidate-badge"));
      card.append(head, element("p", edge.link.description || "Associação extraída"));
      for (const evidence of edge.link.evidence || []) card.append(element("strong", evidence.document), element("blockquote", evidence.text));
      if (!(edge.link.evidence || []).length) card.append(element("small", "Evidência não localizada; relação não verificada."));
      return card;
    }
    if (edge.kind === "shared_terms") {
      head.append(element("strong", `${source} ↔ ${target}`), element("span", "Palavras em comum · candidata", "atlas-candidate-badge"));
      card.append(head, element("p", `Palavras em comum nos documentos: ${edge.link.terms.join(", ")}.`),
                  element("small", "Coincidência textual; não confirma uma relação. Os trechos mostram uma das palavras; as demais podem estar em outras partes."));
      for (const evidence of edge.link.evidence) card.append(element("strong", evidence.document), element("blockquote", evidence.text));
      const other = direction === "out" ? edge.target : edge.source;
      const button = element("button", "Abrir outro documento", "atlas-inline-link"); button.type = "button";
      button.addEventListener("click", () => selectNode(other, true)); card.append(button);
      return card;
    }
    head.append(element("strong", title), element("span", edge.kind === "contains" ? "Trecho da fonte" : edge.kind === "supports" ? "Mencionado no trecho" : "REQUIRES · candidata", "atlas-candidate-badge"));
    if (edge.kind === "contains" || edge.kind === "supports") {
      card.append(head, element("small", edge.fragment.document), element("blockquote", edge.fragment.text));
      return card;
    }
    card.append(head, element("small", `${edge.candidate.document} · ${edge.candidate.origin || "origem não informada"}`));
    const quote = element("blockquote", edge.candidate.text);
    card.append(quote);
    if (Number.isInteger(edge.candidate.span.start) && Number.isInteger(edge.candidate.span.end))
      card.append(element("code", `chars [${edge.candidate.span.start}, ${edge.candidate.span.end})`));
    const connected = direction === "out" ? edge.target : edge.source;
    const link = element("button", `Abrir ${direction === "out" ? target : source}`, "atlas-inline-link"); link.type = "button"; link.addEventListener("click", () => selectNode(connected, true));
    card.append(link);
    return card;
  }

  function selectEdge(edge) {
    if (!state.edges.includes(edge)) return;
    $("atlas-inspector-title").textContent = "Relação e evidência";
    $("atlas-detail").replaceChildren(relationCard(edge, "out"));
  }

  function selectNode(id, animate = false) {
    if (!state.nodeById.has(id)) return;
    state.selected = id; if (animate && physics) { physics.selected.clear(); physics.selected.add(id); physics.syncSelection(); }
    const item = state.nodeById.get(id), detail = $("atlas-detail"); detail.replaceChildren();
    $("atlas-inspector-title").textContent = item.kind === "fragment" ? "Trecho da fonte" : item.label;
    const meta = element("div", undefined, "atlas-node-meta");
    if (item.kind === "unresolved") {
      detail.append(element("p", "Destino ausente ou ambíguo", "atlas-section-label"));
      for (const edge of state.edges.filter(edge => edge.target === id && edge.unresolved)) detail.append(relationCard(edge, "in"));
    } else if (item.kind === "document") {
      meta.append(element("span", `${item.document.chunks} ${item.document.chunks === 1 ? "trecho" : "trechos"}`), element("span", `${item.document.bytes.toLocaleString("pt-BR")} bytes`));
      detail.append(element("p", "Documento", "atlas-section-label"), meta);
      if (state.data?.folders_available && state.folderRequest) {
        const label = element("label", "Pasta no Atlas "), select = document.createElement("select");
        select.setAttribute("aria-label", "Pasta do documento");
        select.add(new Option("Sem pasta", ""));
        for (const folder of state.data.organization.folders) select.add(new Option(folder.name, folder.id));
        select.value = state.data.organization.assignments[item.document.node_id] || "";
        select.addEventListener("change", async () => {
          try {
            await state.folderRequest("/api/atlas/folders/move", {document_id: item.document.node_id, folder_id: select.value || null});
            if (select.value) state.data.organization.assignments[item.document.node_id] = select.value;
            else delete state.data.organization.assignments[item.document.node_id];
            window.dispatchEvent(new CustomEvent("nexus-atlas-refresh"));
          } catch (error) { setStatus(error.message); select.value = state.data.organization.assignments[item.document.node_id] || ""; }
        });
        label.append(select); detail.append(label);
      }
      const explicit = state.edges.filter((edge) => edge.kind === "explicit" && (edge.source === id || edge.target === id));
      if (explicit.length) { detail.append(element("h4", "Links entre documentos")); for (const edge of explicit) detail.append(relationCard(edge, edge.source === id ? "out" : "in")); }
      const unresolved = state.data?.unresolved_links?.[item.document.node_id] || {};
      const missing = Object.entries(unresolved);
      if (missing.length) {
        detail.append(element("h4", "Referências pendentes"));
        for (const [name, count] of missing) detail.append(element("p", `${name} · ${count} referência(s)`));
      }
      const related = state.edges.filter((edge) => edge.kind === "shared_terms" && (edge.source === id || edge.target === id));
      if (related.length) { detail.append(element("h4", "Documentos com palavras em comum")); for (const edge of related) detail.append(relationCard(edge, edge.source === id ? "out" : "in")); }
      const knowledge = state.edges.filter(edge => edge.kind === "knowledge" && (edge.source === id || edge.target === id));
      if (knowledge.length) { detail.append(element("h4", "Conceitos extraídos")); for (const edge of knowledge) detail.append(relationCard(edge, "out")); }
      const excerpts = (state.data?.fragments || []).filter((fragment) => fragment.span?.document_revision_id === item.document.revision_id)
        .map((fragment) => ({source: id, target: `fragment:${fragment.span.evidence_id}`, kind: "contains", fragment}));
      if (excerpts.length) { detail.append(element("h4", `${excerpts.length} ${excerpts.length === 1 ? "trecho exibido" : "trechos exibidos"}`)); for (const edge of excerpts) detail.append(relationCard(edge, "out")); }
      const sourceEdges = state.edges.filter((edge) => edge.kind === "requires" && edge.candidate.span.document_revision_id === item.document.revision_id);
      if (sourceEdges.length) {
        detail.append(element("h4", `${sourceEdges.length} relações candidatas neste arquivo`));
        for (const edge of sourceEdges) detail.append(relationCard(edge, "out"));
      } else if ($("atlas-show-fragments").checked) detail.append(element("p", "Nenhuma relação de requisito candidata foi extraída deste documento.", "atlas-inspector-empty"));
    } else if (item.kind === "fragment") {
      detail.append(element("p", "Trecho da fonte", "atlas-section-label"), element("h4", item.fragment.document),
                    element("blockquote", item.fragment.text), element("code", `chars [${item.fragment.span.start}, ${item.fragment.span.end})`));
    } else {
      meta.append(element("span", `Grupo ${item.component + 1}`), element("span", `${item.degree} relações`), element("span", "rótulo textual"));
      detail.append(element("p", "Entidade candidata", "atlas-section-label"), meta);
      if (item.entity?.description) detail.append(element("p", item.entity.description));
      const connections = state.edges.filter(edge => edge.kind === "knowledge" && (edge.source === id || edge.target === id));
      if (connections.length) { detail.append(element("h4", "Relações e evidências")); for (const edge of connections) detail.append(relationCard(edge, edge.source === id ? "out" : "in")); }
    const outgoing = state.edges.filter((edge) => edge.kind === "requires" && edge.source === id), incoming = state.edges.filter((edge) => edge.kind === "requires" && edge.target === id);
      if (outgoing.length) {
        detail.append(element("h4", `Requer (${outgoing.length})`));
        for (const edge of outgoing) detail.append(relationCard(edge, "out"));
      }
      if (incoming.length) {
        detail.append(element("h4", `Necessário para (${incoming.length})`));
        for (const edge of incoming) detail.append(relationCard(edge, "in"));
      }
      if (!outgoing.length && !incoming.length && !connections.length) detail.append(element("p", "Nenhuma relação candidata neste recorte.", "atlas-inspector-empty"));
    }
    renderer?.select(id, animate);
    if (state.mode === "neural") neural?.select(id, true);
    renderList();
    if (state.mode === "focus") { state.focused = id; $("atlas-focus-anchor").value = id; updateVisibleGraph(); }
  }

  function findDirectedPath(sourceId, targetId) {
    if (!state.nodeById.has(sourceId) || !state.nodeById.has(targetId)) return null;
    const queue = [sourceId], predecessor = new Map([[sourceId, null]]);
    for (let cursor = 0; cursor < queue.length; cursor++) {
      const current = queue[cursor];
      if (current === targetId) break;
      for (const edge of state.directedAdjacency.get(current) || []) {
        if (predecessor.has(edge.target)) continue;
        predecessor.set(edge.target, {previous: current, edge}); queue.push(edge.target);
      }
    }
    if (!predecessor.has(targetId)) return null;
    const path = [], nodes = [targetId];
    let current = targetId;
    while (current !== sourceId) { const step = predecessor.get(current); path.push(step.edge); current = step.previous; nodes.push(current); }
    path.reverse(); nodes.reverse(); return {edges: path, nodes};
  }

  function updateCount() {
    const nodeCount = state.nodes.length;
    const documents = state.nodes.filter((item) => item.kind === "document").length;
    const links = state.edges.filter((edge) => edge.kind === "explicit").length;
    const suggestions = state.edges.filter((edge) => edge.kind === "shared_terms").length;
    setStatus(`${documents} docs · ${links} ${links === 1 ? "link" : "links"}${$("atlas-show-related").checked ? ` · ${suggestions} sugestões` : ""}`);
    $("atlas-result-limit").textContent = state.truncated ? "Parcial" : "";
    $("atlas-result-limit").title = state.truncated ? "O limite de referências exibidas foi atingido; o mapa está incompleto." : "";
    $("atlas-empty").hidden = nodeCount > 0;
    if (!nodeCount) $("atlas-empty").textContent = "Adicione fontes para ver documentos e relações neste mapa.";
  }

  async function render(data) {
    state.data = data;
    const folders = $("atlas-folders");
    folders.replaceChildren();
    if (data.folders_available && state.folderRequest) {
      const heading = element("h3", "Pastas"), list = element("ul");
      for (const folder of data.organization.folders) {
        const names = data.documents.filter(doc => data.organization.assignments[doc.node_id] === folder.id).map(doc => doc.name);
        list.append(element("li", `${folder.name} (${names.length})${names.length ? ": " + names.join(", ") : ""}`));
      }
      const form = document.createElement("form"), input = document.createElement("input"), button = element("button", "Criar pasta");
      input.placeholder = "Nome da pasta"; input.maxLength = 100; input.required = true; input.setAttribute("aria-label", "Nome da pasta");
      button.type = "submit"; form.append(input, button);
      form.addEventListener("submit", async event => {
        event.preventDefault(); button.disabled = true;
        try { await state.folderRequest("/api/atlas/folders/create", {name: input.value}); window.dispatchEvent(new CustomEvent("nexus-atlas-refresh")); }
        catch (error) { setStatus(error.message); button.disabled = false; }
      });
      folders.append(heading, list, form);
    }
    const graph = makeGraph(data);
    state.selected = null; state.focused = null; state.pathEdgeIds.clear();
    $("atlas-inspector-title").textContent = "Itens do mapa";
    $("atlas-detail").replaceChildren(element("p", "Selecione um item no mapa ou na lista para inspecionar suas evidências e relações candidatas.", "atlas-inspector-empty"));
    state.nodes = graph.nodes; state.edges = graph.edges; state.truncated = graph.truncated;
    state.nodeById = new Map(state.nodes.map((item) => [item.id, item]));
    buildAdjacency();
    const iterations = defaultIterations(graph.nodes.length);
    const started = performance.now();
    const result = await layout(graph, iterations);
    if (state.nodes !== graph.nodes) return;
    state.componentCount = result.componentCount;
    renderOptions(); updateCount(); renderer?.update({nodes: state.nodes, edges: state.edges});
    neural?.update({nodes: state.nodes, edges: state.edges});
    physics?.setGraph({nodes: state.nodes, edges: state.edges});
    applyColorGroups();
    pinStatus.textContent = `${physics?.pinned.size || 0} fixado(s)`;
    physicsNotice.textContent = state.nodes.length > 1000 ? "Física pausada: mais de 1.000 nós no mapa." : state.mode === "constellation" ? "Repulsão e atração animam o mapa. Ajuste a física ou arraste os nós." : "Física limitada a 1.000 nós; grupos de conhecimento são derivados das relações.";
    updateVisibleGraph();
    renderList(); setLayoutStatus(`${iterations} ITERAÇÕES · ${Math.round(performance.now() - started)}ms`);
  }

  async function setMode(mode) {
    if (!["universe", "focus", "constellation", "neural"].includes(mode)) return;
    const wasNeural = state.mode === "neural", isNeural = mode === "neural";
    if (isNeural && !wasNeural) {
      neuralPriorPaused = physics?.paused || false;
      physics?.setPaused(true);
      if (!neural) neural = window.NexusNeural($("atlas-neural"), id => selectNode(id), edge => selectEdge(edge));
      neural.update({nodes: state.nodes, edges: state.edges});
    } else if (wasNeural && !isNeural) physics?.setPaused(neuralPriorPaused);
    $("atlas-view").classList.toggle("is-neural", isNeural);
    neural?.show(isNeural);
    const wasConstellation = state.mode === "constellation", isConstellation = mode === "constellation";
    const changedLayout = wasConstellation !== isConstellation;
    if (changedLayout) {
      const oldCache = wasConstellation ? state.constellationCache : state.positionCache;
      for (const item of state.nodes) oldCache.set(item.id, [item.x, item.y]);
      const nextCache = isConstellation ? state.constellationCache : state.positionCache;
      for (const item of state.nodes) if (physics?.pinned.has(item.id) && !nextCache.has(item.id)) nextCache.set(item.id, [item.x, item.y]);
      if (isConstellation) {
        state.priorPaused = physics?.paused || false;
        state.priorLabels = $("atlas-show-labels").checked;
        $("atlas-show-labels").checked = false;
        physics?.setPaused(true);
      } else {
        $("atlas-show-labels").checked = state.priorLabels;
      }
      renderer?.setLabelsVisible($("atlas-show-labels").checked);
      renderer?.setAppearance({constellation: isConstellation, lightTheme: !darkTheme.checked});
      physics?.setLayoutMode(isConstellation ? "constellation" : "organic");
      $("atlas-view").classList.toggle("is-constellation", isConstellation);
    }
    state.mode = mode;
    for (const button of document.querySelectorAll(".atlas-mode-tab")) {
      const active = button.dataset.mode === mode;
      button.classList.toggle("selected", active); button.setAttribute("aria-selected", String(active));
    }
    $("atlas-depth-wrap").hidden = mode !== "focus";
    $("atlas-focus-tools").hidden = mode !== "focus";
    if (mode === "focus" && !state.focused && state.selected) state.focused = state.selected;
    if (changedLayout && state.nodes.length) {
      try {
        const graph = {nodes: state.nodes, edges: state.edges};
        const result = await layout(graph);
        if (state.mode !== mode || state.nodes !== graph.nodes) return;
        state.componentCount = result.componentCount;
        renderer?.update(graph); physics?.setGraph(graph);
        physics?.setPaused(isConstellation ? false : state.priorPaused);
        if (state.selected) { renderer?.select(state.selected); physics?.selected.add(state.selected); physics?.syncSelection(); }
        renderOptions();
      } catch (_) { error("Não foi possível organizar o mapa."); return; }
    } else if (changedLayout) physics?.setPaused(isConstellation ? false : state.priorPaused);
    if (actions.firstElementChild) actions.firstElementChild.textContent = physics?.paused ? "Retomar" : "Pausar";
    if (isNeural) physics?.setPaused(true);
    physicsNotice.textContent = state.nodes.length > 1000 ? "Física pausada: mais de 1.000 nós no mapa." : isConstellation ? "Repulsão e atração animam o mapa. Ajuste a física ou arraste os nós." : "Física limitada a 1.000 nós; grupos de conhecimento são derivados das relações.";
    updateVisibleGraph({fit: changedLayout || (mode === "focus" && Boolean(state.focused))});
    if (isNeural && !wasNeural) { neural?.select(state.selected, false); requestAnimationFrame(() => neural?.fit()); }
  }

  const colorGroups = [];
  function applyColorGroups() {
    for (const node of state.nodes) {
      const group = colorGroups.find(g => g.query.value.trim() && node.label.toLocaleLowerCase("pt-BR").includes(g.query.value.trim().toLocaleLowerCase("pt-BR")));
      node.color = group ? group.color.value : null;
    }
    renderer?.refreshPositions();
  }
  $("atlas-add-color-group").addEventListener("click", () => {
    const row = document.createElement("div"), query = document.createElement("input"), color = document.createElement("input"), remove = document.createElement("button");
    query.type = "search"; query.placeholder = "Nome contém…"; query.setAttribute("aria-label", "Filtro do grupo de cor");
    color.type = "color"; color.value = "#a89be0"; color.setAttribute("aria-label", "Cor do grupo");
    remove.type = "button"; remove.textContent = "Remover";
    const group = {query, color}; colorGroups.push(group);
    query.addEventListener("input", applyColorGroups); color.addEventListener("input", applyColorGroups);
    remove.addEventListener("click", () => { colorGroups.splice(colorGroups.indexOf(group), 1); row.remove(); applyColorGroups(); });
    row.append(query, color, remove); $("atlas-color-groups").append(row);
  });
  const controls = $("atlas-physics-controls");
  const presets = {Orgânico: [900,.008,90,.0008,.82,20,1], Elástico: [700,.018,100,.0005,.90,20,1], Constelação: [1800,.006,130,.0003,.82,25,1], Analítico: [700,.009,90,.001,.65,22,.6]};
  const fields = [["repulsion","Repulsão",0,2500,50],["attraction","Atração",0,.03,.001],["distance","Distância",30,200,5],["gravity","Gravidade",0,.004,.0001],["damping","Inércia",.4,.95,.01],["collision","Colisão",0,60,2],["speed","Velocidade",.2,2,.1]];
  const preset = document.createElement("select"); preset.setAttribute("aria-label", "Preset de física"); Object.keys(presets).forEach(name => preset.add(new Option(name,name))); controls.append(preset);
  const inputs = new Map(); for (const [key,label,min,max,step] of fields) { const wrap=document.createElement("label"), input=document.createElement("input"); wrap.textContent=label; input.type="range"; input.min=min; input.max=max; input.step=step; input.value=physics.settings[key]; input.addEventListener("input",()=>physics.configure(key,Number(input.value))); wrap.append(input); controls.append(wrap); inputs.set(key,input); }
  preset.addEventListener("change",()=>fields.forEach(([key],i)=>{ inputs.get(key).value=presets[preset.value][i]; physics.configure(key,presets[preset.value][i]); }));
  for (const [label, key, min, max, step, initial] of [["Tamanho dos nós", "nodeScale", .5, 2, .1, 1], ["Opacidade das relações", "edgeOpacity", .1, 1, .1, 1]]) {
    const wrap = document.createElement("label"), input = document.createElement("input"); wrap.textContent = label;
    input.type = "range"; input.min = min; input.max = max; input.step = step; input.value = initial;
    input.addEventListener("input", () => renderer?.setAppearance({[key]: Number(input.value)})); wrap.append(input); controls.append(wrap);
  }
  darkTheme.addEventListener("change", () => {
    const isDark = darkTheme.checked;
    $("atlas-view").classList.toggle("is-dark", isDark);
    renderer?.setAppearance({lightTheme: !isDark});
  });
  const actions=document.createElement("div"); actions.className="atlas-physics-actions";
  for(const [label,fn] of [["Pausar",e=>{e.target.textContent=physics.togglePause()?"Retomar":"Pausar";}],["Fixar / soltar",()=>{const count=physics.togglePin(); pinStatus.textContent= count + " fixado(s)";}],["Restaurar layout",()=>{physics.reset(); pinStatus.textContent="0 fixado(s)";}]]) {const b=document.createElement("button"); b.type="button";b.textContent=label;b.addEventListener("click",fn);actions.append(b);}
  const physicsNotice=document.createElement("p"); controls.append(physicsNotice);
  const pinStatus=document.createElement("small"); pinStatus.textContent="0 fixado(s)"; controls.append(actions,pinStatus); const hint=document.createElement("p"); hint.textContent="Arraste um nó. Shift + clique seleciona vários; Alt + arraste move o grupo conectado. Selecione pela lista para fixar."; controls.append(hint);
  $("atlas-search").addEventListener("input", () => {
    state.searchTerm = $("atlas-search").value.trim(); updateVisibleGraph();
  });
  $("atlas-items").addEventListener("scroll", () => {
    const start = Math.max(0, Math.floor($("atlas-items").scrollTop / 38) - 8);
    if (start !== lastListStart) renderList();
  }, {passive: true});
  $("atlas-component-filter").addEventListener("change", () => { state.componentFilter = $("atlas-component-filter").value; updateVisibleGraph({fit: true}); });
  $("atlas-depth").addEventListener("change", () => updateVisibleGraph({fit: true}));
  $("atlas-focus-anchor").addEventListener("change", () => {
    state.focused = $("atlas-focus-anchor").value || null;
    state.pathEdgeIds.clear(); updateVisibleGraph({fit: true});
    if (state.focused) selectNode(state.focused);
  });
  $("atlas-find-path").addEventListener("click", () => {
    const start = $("atlas-focus-anchor").value, end = $("atlas-path-target").value;
    state.pathEdgeIds.clear();
    if (!start || !end) { $("atlas-path-status").textContent = "Escolha origem e destino para procurar um caminho dirigido."; updateVisibleGraph(); return; }
    const path = findDirectedPath(start, end);
    if (!path) { $("atlas-path-status").textContent = "Nenhum caminho dirigido sustentado por candidatas REQUIRES foi encontrado."; updateVisibleGraph(); return; }
    for (const edge of path.edges) state.pathEdgeIds.add(edge.evidenceId);
    state.focused = start; state.mode = "focus";
    for (const button of document.querySelectorAll(".atlas-mode-tab")) { const active = button.dataset.mode === "focus"; button.classList.toggle("selected", active); button.setAttribute("aria-selected", String(active)); }
    $("atlas-focus-tools").hidden = false; $("atlas-depth-wrap").hidden = false;
    renderer?.setVisibleNodeIds(new Set(path.nodes)); renderer?.setHighlightedEvidence(state.pathEdgeIds); renderer?.fit(true);
    $("atlas-path-status").textContent = `Caminho dirigido com ${path.edges.length} relações candidatas. As relações seguem de ação para pré-requisito.`;
    renderList();
  });
  $("atlas-focus-clear").addEventListener("click", () => { state.pathEdgeIds.clear(); state.focused = null; $("atlas-path-status").textContent = ""; updateVisibleGraph(); });
  $("atlas-mode-universe").addEventListener("click", () => setMode("universe"));
  $("atlas-mode-focus").addEventListener("click", () => setMode("focus"));
  $("atlas-mode-constellation").addEventListener("click", () => setMode("constellation"));
  $("atlas-mode-neural").addEventListener("click", () => setMode("neural"));
  document.querySelector(".atlas-mode-tabs").addEventListener("keydown", (event) => {
    if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
    event.preventDefault(); const modes = [...document.querySelectorAll(".atlas-mode-tab")];
    const index = modes.indexOf(document.activeElement), next = (index + (event.key === "ArrowRight" ? 1 : -1) + modes.length) % modes.length;
    modes[next].focus(); modes[next].click();
  });
  $("atlas-zoom-in").addEventListener("click", () => state.mode === "neural" ? neural?.zoom(1.25) : renderer?.zoomBy(1.25));
  $("atlas-show-unresolved").addEventListener("change", () => updateVisibleGraph({fit: true}));
  $("atlas-show-orphans").addEventListener("change", () => updateVisibleGraph({fit: true}));
  $("atlas-show-labels").addEventListener("change", (event) => renderer?.setLabelsVisible(event.target.checked));
  for (const id of ["atlas-show-related", "atlas-show-fragments"]) $(id).addEventListener("change", async () => {
    if (!state.data) return;
    try { await render(state.data); } catch (_) { error("Não foi possível atualizar o mapa."); }
  });
  $("atlas-zoom-out").addEventListener("click", () => state.mode === "neural" ? neural?.zoom(0.8) : renderer?.zoomBy(0.8));
  $("atlas-reset").addEventListener("click", () => state.mode === "neural" ? neural?.fit() : renderer?.fit(true));
  /* layout budget is set by the bounded local default */
  $("atlas-refresh").addEventListener("click", () => window.dispatchEvent(new CustomEvent("nexus-atlas-refresh")));
  document.addEventListener("keydown", (event) => {
    const target = event.target;
    const typing = target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
    if (event.key === "/" && !$("atlas-view").hidden && !typing) { event.preventDefault(); $("atlas-search").focus(); }
  });
  $("atlas-inspector-toggle").addEventListener("click", () => {
    state.inspectorCollapsed = !state.inspectorCollapsed;
    $("atlas-inspector").classList.toggle("collapsed", state.inspectorCollapsed);
    $("atlas-inspector").parentElement.classList.toggle("inspector-collapsed", state.inspectorCollapsed);
    $("atlas-inspector-toggle").setAttribute("aria-expanded", String(!state.inspectorCollapsed));
    $("atlas-inspector-toggle").setAttribute("aria-label", state.inspectorCollapsed ? "Expandir inspetor" : "Recolher inspetor");
    renderer?.resize();
  });

  return {
    clear, error, render,
    setFolderRequest(request) { state.folderRequest = request; },
    setMode,
  };
})();
