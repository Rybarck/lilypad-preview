"use strict";

const $ = (id) => document.getElementById(id);
let projectId = sessionStorage.getItem("nexus-project") || "local";
const originalFetch = window.fetch.bind(window);
window.fetch = (input, options = {}) => {
  const url = typeof input === "string" ? input : input.url;
  if (url && (url.startsWith("/api/") || url.startsWith(location.origin + "/api/"))) {
    const headers = new Headers(options.headers || (input instanceof Request ? input.headers : undefined));
    headers.set("X-Nexus-Project", projectId);
    return originalFetch(input, {...options, headers});
  }
  return originalFetch(input, options);
};
const state = {token: "", aiEnabled: false, current: null, conversations: [], busy: false, controller: null,
               attachments: [], readingAttachments: false, uploadingSources: false};
let messageSequence = 0;
let frogCanvas = null, frogHandle = null, frogActive = null, frogIdleTimer = null;
let chatgptInfo = null;
let chatgptPollGeneration = 0;

function node(tag, text, className) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = String(text);
  if (className) item.className = className;
  return item;
}

function actionIcon(pathData) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", pathData);
  svg.append(path);
  return svg;
}

function frogFallback() {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 200 200");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", "M100 170 C58 170 24 160 24 126 C24 104 33 92 44 85 C38 63 50 40 70 40 C86 40 95 50 100 57 C105 50 114 40 130 40 C150 40 162 63 156 85 C167 92 176 104 176 126 C176 160 142 170 100 170 Z");
  path.setAttribute("fill", "#a9d64a"); svg.append(path);
  for (const x of [70, 130]) {
    const eye = document.createElementNS("http://www.w3.org/2000/svg", "ellipse");
    eye.setAttribute("cx", String(x)); eye.setAttribute("cy", "70");
    eye.setAttribute("rx", "8"); eye.setAttribute("ry", "14"); eye.setAttribute("fill", "#0a0c09");
    svg.append(eye);
  }
  return svg;
}

function createFrogSlot() {
  const slot = node("div", undefined, "frog-slot");
  slot.setAttribute("aria-hidden", "true"); slot.append(frogFallback());
  return slot;
}

function activateFrog(slot, stateName = "idle") {
  clearTimeout(frogIdleTimer);
  if (frogActive && frogActive !== slot) {
    frogActive.parentElement?.classList.remove("has-frog");
    frogActive.remove();
  }
  if (!slot) {
    frogHandle?.destroy(); frogHandle = null; frogCanvas = null; frogActive = null;
    return;
  }
  frogActive = slot;
  slot.parentElement?.classList.add("has-frog");
  slot.dataset.state = stateName;
  if (!frogCanvas) {
    if (!window.NexusFrog?.mountFrog) return;
    const canvas = node("canvas", undefined, "frog-canvas");
    slot.replaceChildren(canvas);
    try { frogHandle = window.NexusFrog.mountFrog(canvas, {state: stateName, animate: true, followPointer: true}); }
    catch (_) { frogHandle = null; }
    if (!frogHandle) { slot.replaceChildren(frogFallback()); return; }
    frogCanvas = canvas;
  } else {
    slot.replaceChildren(frogCanvas);
    frogHandle.update({state: stateName}); frogHandle.resize();
  }
}

function setFrogState(stateName) {
  clearTimeout(frogIdleTimer);
  if (frogActive) frogActive.dataset.state = stateName;
  frogHandle?.update({state: stateName});
  if (stateName === "done") frogIdleTimer = setTimeout(() => {
    if (frogActive) frogActive.dataset.state = "idle";
    frogHandle?.update({state: "idle"});
  }, 4000);
}

function showWelcomeFrog() {
  const holder = $("welcome-frog");
  if (!holder || $("welcome").hidden) return;
  const slot = holder.querySelector(".frog-slot") || createFrogSlot();
  if (!slot.isConnected) holder.append(slot);
  activateFrog(slot, "idle");
}

function restoreLatestFrog() {
  const messages = $("messages").querySelectorAll(".message.assistant");
  const last = messages[messages.length - 1];
  if (last) {
    const slot = last.querySelector(".frog-slot") || createFrogSlot();
    if (!slot.isConnected) last.prepend(slot);
    activateFrog(slot);
  } else {
    activateFrog(null);
    showWelcomeFrog();
  }
}

function status(text, error = false) {
  $("status").textContent = text;
  $("status").className = error ? "status error" : "status";
}

async function request(path, body) {
  const options = body === undefined ? {headers: state.token ? {"X-Nexus-Token": state.token} : {}} : {
    method: "POST",
    headers: {"Content-Type": "application/json", "X-Nexus-Token": state.token},
    body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  let data;
  try { data = await response.json(); } catch (_) { throw new Error("Resposta inválida do servidor."); }
  if (!response.ok) throw new Error(typeof data.error === "string" ? data.error : "Falha na solicitação.");
  return data;
}

window.NexusAtlas?.setFolderRequest(request);

function conversationPath(id, suffix = "") {
  return `/api/conversations/${encodeURIComponent(id)}${suffix}`;
}

function setBusy(value) {
  state.busy = value;
  $("send").type = value ? "button" : "submit";
  $("send").disabled = !value && state.readingAttachments;
  $("send").setAttribute("aria-label", value ? "Interromper resposta" : "Enviar mensagem");
  $("send").title = value ? "Interromper resposta" : "Enviar mensagem";
  $("send").querySelector(".send-icon").toggleAttribute("hidden", value);
  $("send").querySelector(".stop-icon").toggleAttribute("hidden", !value);
  $("new-chat").disabled = value;
  renderAttachments();
}

function requireIdle() {
  if (!state.busy && !state.readingAttachments && !state.uploadingSources) return true;
  status("Aguarde a operação atual antes de trocar de conversa.");
  return false;
}

function renderList() {
  const list = $("conversation-list");
  list.replaceChildren();
  const filter = $("chat-search").value.trim().toLocaleLowerCase();
  const matches = state.conversations.filter((item) => String(item.title || "Nova conversa").toLocaleLowerCase().includes(filter));
  if (!matches.length) list.append(node("p", filter ? "Nenhuma conversa encontrada." : "Suas conversas aparecerão aqui.", "sidebar-empty"));
  for (const item of matches) {
    const row = node("div", undefined, `chat-item${item.id === state.current ? " selected" : ""}`);
    const open = node("button", item.title || "Nova conversa", "chat-select");
    open.type = "button";
    if (item.id === state.current) open.setAttribute("aria-current", "page");
    open.addEventListener("click", () => { if (requireIdle()) openConversation(item.id); });
    const rename = node("button", "✎", "item-action");
    rename.type = "button"; rename.setAttribute("aria-label", `Renomear ${item.title || "conversa"}`);
    rename.addEventListener("click", async () => {
      if (!requireIdle()) return;
      const title = window.prompt("Novo título da conversa:", item.title || "");
      if (title === null || !title.trim()) return;
      try {
        await request(conversationPath(item.id, "/rename"), {title: title.trim()});
        await refreshList();
        if (state.current === item.id) $("conversation-title").textContent = title.trim();
      } catch (error) { status(error.message, true); }
    });
    const remove = node("button", "×", "item-action");
    remove.type = "button"; remove.setAttribute("aria-label", `Excluir ${item.title || "conversa"}`);
    remove.addEventListener("click", async () => {
      if (!requireIdle() || !window.confirm("Excluir esta conversa?")) return;
      try {
        await request(conversationPath(item.id, "/delete"), {});
        if (state.current === item.id) clearConversation();
        await refreshList();
        status("Conversa excluída.");
      } catch (error) { status(error.message, true); }
    });
    row.append(open, rename, remove);
    list.append(row);
  }
}

async function refreshList() {
  const data = await request("/api/conversations");
  if (!Array.isArray(data.conversations)) throw new Error("Histórico indisponível.");
  state.conversations = data.conversations;
  renderList();
}

async function refreshProjects() {
  const data = await request("/api/projects");
  const list = $("project-list");
  list.replaceChildren();
  for (const project of data.projects) {
    const row = node("div", undefined, "project-row");
    const option = node("button", undefined, "project-option");
    option.type = "button";
    option.append(node("span", project.name, "project-option-name"));
    if (project.id === projectId) {
      $("project-name").textContent = project.name;
      option.setAttribute("aria-current", "true");
      option.append(node("span", "✓", "project-check"));
    }
    option.addEventListener("click", async () => {
      if (!requireIdle()) return;
      if (project.id === projectId) { closeProjectMenu(); return; }
      try { await switchProject(project.id); } catch (error) { status(error.message, true); }
    });
    row.append(option);
    if (project.id !== "local") {
      const more = node("button", "•••", "project-more");
      more.type = "button";
      more.setAttribute("aria-label", `Opções de ${project.name}`);
      more.setAttribute("aria-expanded", "false");
      const actions = node("div", undefined, "project-actions");
      actions.hidden = true;
      const remove = node("button", "Excluir projeto", "project-delete");
      remove.type = "button";
      remove.addEventListener("click", async () => {
        if (!requireIdle()) return;
        if (!window.confirm(`Excluir “${project.name}” e todas as suas conversas e fontes? Esta ação não pode ser desfeita.`)) return;
        remove.disabled = true;
        try {
          await request("/api/projects/delete", {project_id: project.id});
          if (project.id === projectId) await switchProject("local");
          else await refreshProjects();
        } catch (error) { status(error.message, true); remove.disabled = false; }
      });
      more.addEventListener("click", () => {
        const opening = actions.hidden;
        list.querySelectorAll(".project-actions").forEach((item) => { item.hidden = true; });
        list.querySelectorAll(".project-more").forEach((item) => item.setAttribute("aria-expanded", "false"));
        actions.hidden = !opening;
        more.setAttribute("aria-expanded", String(opening));
        if (opening) remove.focus();
      });
      actions.append(remove);
      row.append(more, actions);
    }
    list.append(row);
  }
}

async function switchProject(id) {
  sessionStorage.setItem("nexus-project", id);
  window.location.assign("/");
}

let projectMenuTimer;
function closeProjectMenu(restoreFocus = false) {
  const menu = $("project-menu");
  if (menu.hidden || $("project-select").getAttribute("aria-expanded") !== "true") return;
  restoreFocus = restoreFocus || menu.contains(document.activeElement);
  clearTimeout(projectMenuTimer);
  $("project-select").setAttribute("aria-expanded", "false");
  menu.inert = true;
  menu.classList.remove("is-open");
  menu.classList.add("is-closing");
  const delay = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 260;
  projectMenuTimer = setTimeout(() => { menu.hidden = true; menu.classList.remove("is-closing"); }, delay);
  if (restoreFocus) $("project-select").focus();
}
$("project-select").addEventListener("click", () => {
  if (!requireIdle()) return;
  if ($("project-select").getAttribute("aria-expanded") === "true") { closeProjectMenu(); return; }
  clearTimeout(projectMenuTimer);
  const menu = $("project-menu");
  menu.classList.remove("is-closing");
  menu.hidden = false;
  menu.inert = false;
  $("project-select").setAttribute("aria-expanded", "true");
  requestAnimationFrame(() => requestAnimationFrame(() => {
    if ($("project-select").getAttribute("aria-expanded") === "true") menu.classList.add("is-open");
  }));
  $("project-list").querySelector("[aria-current]")?.focus();
});
document.addEventListener("click", (event) => {
  if (!$('project-menu').hidden && !event.target.closest(".project-section")) closeProjectMenu();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !$("project-menu").hidden) { event.preventDefault(); closeProjectMenu(true); }
});
$("project-create").addEventListener("click", async () => {
  if (!requireIdle()) return;
  closeProjectMenu();
  const name = window.prompt("Nome do novo projeto:");
  if (name === null || !name.trim()) return;
  try {
    const result = await request("/api/projects", {name: name.trim()});
    await switchProject(result.id);
  } catch (error) { status(error.message, true); }
});

function clearConversation() {
  if (!$("file-viewer").hidden) closeFileViewer();
  activateFrog(null);
  state.current = null;
  state.attachments = []; renderAttachments();
  $("conversation-title").textContent = "Nova conversa";
  $("messages").replaceChildren();
  $("welcome").hidden = false;
  showWelcomeFrog();
  renderList();
}

// Model and document output is untrusted. Build DOM nodes and assign textContent;
// never insert model-generated HTML. This is a deliberately small Markdown subset.
function inlineText(parent, text) {
  const pattern = /(\*\*[^*\n]+\*\*|`[^`\n]+`|\[[^\]\n]+\]\(https?:\/\/[^\s)]+\))/g;
  let last = 0;
  for (const match of text.matchAll(pattern)) {
    parent.append(document.createTextNode(text.slice(last, match.index)));
    const part = match[0];
    if (part.startsWith("**")) parent.append(node("strong", part.slice(2, -2)));
    else if (part.startsWith("`")) parent.append(node("code", part.slice(1, -1)));
    else {
      const parsed = part.match(/^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/);
      const link = node("a", parsed[1]); link.href = parsed[2]; link.target = "_blank"; link.rel = "noopener noreferrer";
      parent.append(link);
    }
    last = match.index + part.length;
  }
  parent.append(document.createTextNode(text.slice(last)));
}

function renderText(parent, text) {
  const lines = String(text ?? "").split("\n");
  let paragraph = [], list = null, code = null;
  const flushParagraph = () => {
    if (paragraph.length) { const p = node("p"); inlineText(p, paragraph.join("\n")); parent.append(p); }
    paragraph = [];
  };
  const flushList = () => { if (list) parent.append(list); list = null; };
  const flushCode = () => {
    if (code !== null) { const pre = node("pre"); pre.append(node("code", code.join("\n"))); parent.append(pre); }
    code = null;
  };
  const cells = (line) => line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
  for (let lineIndex = 0; lineIndex < lines.length; lineIndex++) {
    const line = lines[lineIndex];
    if (/^\s*```/.test(line)) {
      if (code !== null) flushCode();
      else { flushParagraph(); flushList(); code = []; }
      continue;
    }
    if (code !== null) { code.push(line); continue; }
    const separator = lines[lineIndex + 1];
    if (line.includes("|") && separator && separator.includes("|") &&
        cells(separator).every((cell) => /^:?-{3,}:?$/.test(cell)) && cells(line).length === cells(separator).length) {
      flushParagraph(); flushList();
      const table = node("table"), head = node("thead"), headerRow = node("tr"), body = node("tbody");
      for (const value of cells(line)) { const cell = node("th"); inlineText(cell, value); headerRow.append(cell); }
      head.append(headerRow); table.append(head, body); lineIndex++;
      while (lineIndex + 1 < lines.length && lines[lineIndex + 1].includes("|")) {
        const row = node("tr");
        for (const value of cells(lines[++lineIndex])) { const cell = node("td"); inlineText(cell, value); row.append(cell); }
        body.append(row);
      }
      const wrapper = node("div", undefined, "table-wrap"); wrapper.append(table); parent.append(wrapper);
      continue;
    }
    const heading = line.match(/^(#{1,3})\s+(.+)$/);
    if (heading) { flushParagraph(); flushList(); const title = node(`h${heading[1].length + 2}`); inlineText(title, heading[2]); parent.append(title); continue; }
    const bullet = line.match(/^\s*[-*]\s+(.+)$/);
    const numbered = line.match(/^\s*\d+[.)]\s+(.+)$/);
    if (bullet || numbered) {
      flushParagraph();
      const tag = bullet ? "UL" : "OL";
      if (list && list.tagName !== tag) flushList();
      if (!list) list = node(tag.toLowerCase());
      const item = node("li"); inlineText(item, (bullet || numbered)[1]); list.append(item);
    } else if (!line.trim()) { flushParagraph(); flushList(); }
    else { flushList(); paragraph.push(line); }
  }
  flushParagraph(); flushList(); flushCode();
}

const activityNames = {
  hybrid_search: "Busca híbrida nas fontes",
  lexical_search: "Busca nas fontes",
  bm25: "Baseline lexical BM25",
  lexical_seed_search: "Busca de sementes lexicais",
  conditional_extraction: "Análise de condições e alternativas",
  literal_conflict_scan: "Busca de conflitos literais candidatos",
  candidate_requirements: "Análise de requisitos candidatos",
};

function renderActivities(parent, activities, {live = false, expanded = false, openRows = []} = {}) {
  const items = Array.isArray(activities) ? activities.filter((item) => item && typeof item === "object" && typeof item.tool === "string") : [];
  if (!items.length) return;
  const details = node("details", undefined, "activity-log");
  details.open = expanded;
  if (live) details.classList.add("is-live");
  const summary = node("summary", undefined, "activity-summary");
  const chevron = node("span", "›", "activity-chevron"); chevron.setAttribute("aria-hidden", "true");
  const active = live && items.some((item) => item.running);
  const title = active ? "Executando atividades…" : `${items.length} ${items.length === 1 ? "atividade registrada" : "atividades registradas"}`;
  const summaryLabel = node("span", title, "activity-summary-label");
  if (live) { summaryLabel.setAttribute("role", "status"); summaryLabel.setAttribute("aria-live", "polite"); }
  summary.append(chevron, summaryLabel);
  details.append(summary);
  const timeline = node("div", undefined, "activity-timeline");
  for (const [index, item] of items.entries()) {
    const entry = node("div", undefined, "activity-entry");
    const row = node("details", undefined, "activity-row");
    row.open = Boolean(openRows[index]);
    const rowSummary = node("summary", undefined, "activity-row-summary");
    const marker = node("span", undefined, "activity-marker"); marker.setAttribute("aria-hidden", "true");
    if (live && item.running) marker.append(node("span", undefined, "activity-spinner"));
    else marker.append(actionIcon(item.tool === "candidate_requirements" ?
      "M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01" :
      "M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16ZM17 17l4 4"));
    rowSummary.append(marker, node("span", activityNames[item.tool] || item.tool, "activity-name"));
    if (Number.isInteger(item.results) && item.results >= 0) {
      const unit = item.tool === "candidate_requirements" ? (item.results === 1 ? "resultado" : "resultados") : (item.results === 1 ? "trecho" : "trechos");
      rowSummary.append(node("span", `${item.results} ${unit}`, "activity-result"));
    }
    const hasQuery = typeof item.query === "string" && !!item.query;
    const hasSources = Array.isArray(item.source_names);
    const hasDetails = hasQuery || hasSources || (Number.isInteger(item.results) && item.results > 0 && !item.running);
    if (hasDetails) {
      const rowChevron = node("span", "›", "activity-row-chevron"); rowChevron.setAttribute("aria-hidden", "true");
      rowSummary.append(rowChevron);
    }
    row.append(rowSummary);
    if (hasDetails) {
      const box = node("div", undefined, "activity-query");
      if (hasQuery) {
        const top = node("div", undefined, "activity-query-heading");
        top.append(node("span", "Consulta"));
        const copy = node("button", "Copiar", "activity-copy"); copy.type = "button";
        copy.setAttribute("aria-label", "Copiar consulta");
        copy.addEventListener("click", async () => {
          try { await navigator.clipboard.writeText(item.query); status("Consulta copiada."); }
          catch (_) { status("Não foi possível copiar a consulta.", true); }
        });
        top.append(copy); box.append(top, node("pre", item.query));
      }
      if (hasSources) {
        const names = [...new Set(item.source_names.filter((name) => typeof name === "string" && name))];
        const sources = node("div", undefined, "activity-sources");
        sources.append(node("div", "Fontes encontradas", "activity-sources-heading"));
        if (names.length) {
          const list = node("ul");
          for (const name of names) list.append(node("li", name));
          sources.append(list);
        } else if (!item.running) sources.append(node("p", "Nenhuma fonte identificada."));
        if (item.sources_unresolved) sources.append(node("p", "Algumas fontes não puderam ser identificadas."));
        box.append(sources);
      } else if (!item.running && Number.isInteger(item.results) && item.results > 0) {
        box.append(node("p", "As fontes desta atividade não foram registradas.", "activity-sources-note"));
      }
      row.append(box);
    } else rowSummary.addEventListener("click", (event) => event.preventDefault());
    entry.append(row);
    timeline.append(entry);
  }
  details.append(timeline); parent.append(details);
}

let viewerGeneration = 0, viewerRevision = null, viewerReturnFocus = null;
const fileViewer = $("file-viewer"), fileViewerDrag = $("file-viewer-drag"), fileViewerResize = $("file-viewer-resize");
const fileViewerMaximize = $("file-viewer-maximize");
let viewerDragState = null, viewerResizeState = null, viewerRestoreRect = null, viewerMaximized = false;
let viewerCloseTimer = 0, viewerMotionGeneration = 0;
function fileViewerLimits() {
  const maxWidth = Math.max(160, Math.min(840, window.innerWidth - 24));
  const maxHeight = Math.max(160, window.innerHeight - 24);
  return {minWidth: Math.min(320, maxWidth), maxWidth, minHeight: Math.min(240, maxHeight), maxHeight};
}
function placeFileViewer(left, top, width, height) {
  const {minWidth, maxWidth, minHeight, maxHeight} = fileViewerLimits();
  width = Math.max(minWidth, Math.min(maxWidth, width));
  height = Math.max(minHeight, Math.min(maxHeight, height));
  left = Math.max(10, Math.min(window.innerWidth - width - 10, left));
  top = Math.max(10, Math.min(window.innerHeight - height - 10, top));
  fileViewer.style.left = `${left}px`;
  fileViewer.style.top = `${top}px`;
  fileViewer.style.right = "auto";
  fileViewer.style.bottom = "auto";
  fileViewer.style.width = `${width}px`;
  fileViewer.style.height = `${height}px`;
  fileViewerResize.setAttribute("aria-valuemin", String(minWidth));
  fileViewerResize.setAttribute("aria-valuemax", String(maxWidth));
  fileViewerResize.setAttribute("aria-valuenow", String(Math.round(width)));
  fileViewerResize.setAttribute("aria-valuetext", `${Math.round(width)} por ${Math.round(height)} pixels`);
}
function resizeFileViewer(rect, edge, deltaX, deltaY) {
  const {minWidth, maxWidth, minHeight, maxHeight} = fileViewerLimits();
  let width = rect.width, height = rect.height;
  if (edge.includes("e")) width += deltaX;
  if (edge.includes("w")) width -= deltaX;
  if (edge.includes("s")) height += deltaY;
  if (edge.includes("n")) height -= deltaY;
  width = Math.max(minWidth, Math.min(maxWidth, width));
  height = Math.max(minHeight, Math.min(maxHeight, height));
  const left = edge.includes("w") ? rect.left + rect.width - width : rect.left;
  const top = edge.includes("n") ? rect.top + rect.height - height : rect.top;
  placeFileViewer(left, top, width, height);
}
function toggleFileViewerMaximized() {
  if (viewerMaximized) {
    viewerMaximized = false;
    fileViewer.classList.remove("is-maximized");
    fileViewerMaximize.textContent = "□";
    fileViewerMaximize.setAttribute("aria-label", "Maximizar visualizador");
    fileViewerMaximize.title = "Maximizar";
    if (viewerRestoreRect) placeFileViewer(viewerRestoreRect.left, viewerRestoreRect.top, viewerRestoreRect.width, viewerRestoreRect.height);
    viewerRestoreRect = null;
    return;
  }
  const rect = fileViewer.getBoundingClientRect();
  viewerRestoreRect = {left: rect.left, top: rect.top, width: rect.width, height: rect.height};
  viewerMaximized = true;
  fileViewer.classList.add("is-maximized");
  fileViewerMaximize.textContent = "❐";
  fileViewerMaximize.setAttribute("aria-label", "Restaurar tamanho do visualizador");
  fileViewerMaximize.title = "Restaurar";
  placeFileViewer(10, 10, window.innerWidth - 20, window.innerHeight - 20);
}
fileViewerMaximize.addEventListener("click", toggleFileViewerMaximized);
fileViewerDrag.addEventListener("dblclick", (event) => {
  if (event.target.closest("button, a, input, select, textarea")) return;
  toggleFileViewerMaximized();
});
fileViewerDrag.addEventListener("pointerdown", (event) => {
  if (event.button !== 0 || event.target.closest("button, a, input, select, textarea")) return;
  if (viewerMaximized) {
    toggleFileViewerMaximized();
    const restored = fileViewer.getBoundingClientRect();
    placeFileViewer(event.clientX - Math.min(restored.width / 2, 120), event.clientY - 16, restored.width, restored.height);
  }
  const rect = fileViewer.getBoundingClientRect();
  viewerDragState = {id: event.pointerId, x: event.clientX, y: event.clientY, left: rect.left, top: rect.top,
    width: rect.width, height: rect.height};
  fileViewerDrag.setPointerCapture(event.pointerId);
  event.preventDefault();
});
fileViewerDrag.addEventListener("pointermove", (event) => {
  if (!viewerDragState || viewerDragState.id !== event.pointerId) return;
  placeFileViewer(viewerDragState.left + event.clientX - viewerDragState.x,
    viewerDragState.top + event.clientY - viewerDragState.y, viewerDragState.width, viewerDragState.height);
});
function endViewerDrag(event) {
  if (viewerDragState?.id === event.pointerId) viewerDragState = null;
}
fileViewerDrag.addEventListener("pointerup", endViewerDrag);
fileViewerDrag.addEventListener("pointercancel", endViewerDrag);
fileViewerDrag.addEventListener("keydown", (event) => {
  const delta = event.shiftKey ? 48 : 20;
  const movement = {ArrowLeft: [-delta, 0], ArrowRight: [delta, 0], ArrowUp: [0, -delta], ArrowDown: [0, delta]}[event.key];
  if (!movement) return;
  event.preventDefault();
  const rect = fileViewer.getBoundingClientRect();
  placeFileViewer(rect.left + movement[0], rect.top + movement[1], rect.width, rect.height);
});
for (const handle of fileViewer.querySelectorAll(".file-viewer-resize")) {
  handle.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || viewerMaximized) return;
    const rect = fileViewer.getBoundingClientRect();
    viewerResizeState = {id: event.pointerId, x: event.clientX, y: event.clientY,
      edge: handle.dataset.edge || "w", rect: {left: rect.left, top: rect.top, width: rect.width, height: rect.height}};
    handle.setPointerCapture(event.pointerId);
    event.preventDefault();
  });
  handle.addEventListener("pointermove", (event) => {
    if (!viewerResizeState || viewerResizeState.id !== event.pointerId) return;
    resizeFileViewer(viewerResizeState.rect, viewerResizeState.edge,
      event.clientX - viewerResizeState.x, event.clientY - viewerResizeState.y);
  });
  handle.addEventListener("pointerup", endViewerResize);
  handle.addEventListener("pointercancel", endViewerResize);
}
function endViewerResize(event) {
  if (viewerResizeState?.id === event.pointerId) viewerResizeState = null;
}
fileViewerResize.addEventListener("keydown", (event) => {
  if (!( ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End", "PageUp", "PageDown"].includes(event.key))) return;
  event.preventDefault();
  const rect = fileViewer.getBoundingClientRect();
  const step = event.shiftKey ? 80 : 24;
  const {minWidth, maxWidth, minHeight, maxHeight} = fileViewerLimits();
  if (event.key === "Home") placeFileViewer(rect.left, rect.top, minWidth, rect.height);
  else if (event.key === "End") placeFileViewer(rect.left, rect.top, maxWidth, rect.height);
  else if (event.key === "PageUp") placeFileViewer(rect.left, rect.bottom - maxHeight, rect.width, maxHeight);
  else if (event.key === "PageDown") placeFileViewer(rect.left, rect.bottom - minHeight, rect.width, minHeight);
  else if (event.key === "ArrowLeft") placeFileViewer(rect.left + step, rect.top, rect.width - step, rect.height);
  else if (event.key === "ArrowRight") placeFileViewer(rect.left - step, rect.top, rect.width + step, rect.height);
  else if (event.key === "ArrowUp") placeFileViewer(rect.left, rect.bottom - rect.height - step, rect.width, rect.height + step);
  else placeFileViewer(rect.left, rect.bottom - rect.height + step, rect.width, rect.height - step);
});
window.addEventListener("resize", () => {
  if (fileViewer.hidden || !fileViewer.style.left) return;
  if (viewerMaximized) {
    placeFileViewer(10, 10, window.innerWidth - 20, window.innerHeight - 20);
    return;
  }
  const rect = fileViewer.getBoundingClientRect();
  placeFileViewer(rect.left, rect.top, rect.width, rect.height);
});
function closeFileViewer() {
  if (fileViewer.hidden || fileViewer.classList.contains("is-closing")) return;
  viewerGeneration++;
  viewerRevision = null;
  fileViewer.classList.remove("is-opening");
  fileViewer.classList.add("is-closing");
  fileViewer.inert = true;
  viewerDragState = null; viewerResizeState = null;
  const motionGeneration = ++viewerMotionGeneration;
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  viewerCloseTimer = window.setTimeout(() => {
    if (motionGeneration !== viewerMotionGeneration) return;
    fileViewer.hidden = true;
    fileViewer.classList.remove("is-closing");
    fileViewer.inert = false;
    $("file-viewer-content").replaceChildren();
    viewerCloseTimer = 0;
  }, reduceMotion ? 0 : 220);
  if (viewerReturnFocus?.isConnected) viewerReturnFocus.focus();
  viewerReturnFocus = null;
}
$("file-viewer-close").addEventListener("click", closeFileViewer);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !$("file-viewer").hidden) { event.preventDefault(); closeFileViewer(); }
});

async function openFileViewer(name, revision, items, temporary, trigger) {
  const generation = ++viewerGeneration;
  if (viewerCloseTimer) window.clearTimeout(viewerCloseTimer);
  viewerCloseTimer = 0;
  const wasHidden = fileViewer.hidden;
  const motionGeneration = ++viewerMotionGeneration;
  viewerRevision = temporary ? null : revision;
  viewerReturnFocus = trigger;
  fileViewer.inert = false;
  fileViewer.classList.remove("is-closing", "is-opening");
  fileViewer.hidden = false;
  const viewerRect = fileViewer.getBoundingClientRect();
  placeFileViewer(viewerRect.left, viewerRect.top, viewerRect.width, viewerRect.height);
  if (wasHidden) {
    fileViewer.classList.add("is-opening");
    void fileViewer.offsetWidth;
    requestAnimationFrame(() => {
      if (motionGeneration === viewerMotionGeneration && !fileViewer.hidden) fileViewer.classList.remove("is-opening");
    });
  }
  $("file-viewer-title").textContent = name;
  const extension = name.includes(".") ? name.split(".").pop().toUpperCase() : "ARQUIVO";
  $("file-viewer-kind").textContent = extension;
  $("file-viewer-content").replaceChildren();
  $("file-viewer-status").textContent = temporary ? "Somente os trechos registrados nesta resposta estão disponíveis; o arquivo original não foi preservado." : "Carregando conteúdo…";
  $("file-viewer-title").focus({preventScroll: true});
  if (temporary) {
    for (const item of items) {
      const quote = typeof item.text === "string" ? item.text : item.quote;
      if (typeof quote === "string" && quote) $("file-viewer-content").append(node("blockquote", quote, "file-viewer-quote"));
    }
    return;
  }
  try {
    const documentData = await request("/api/documents/view", {revision_id: revision});
    if (generation !== viewerGeneration) return;
    if (typeof documentData.text !== "string") throw new Error("Conteúdo indisponível.");
    $("file-viewer-status").textContent = "Texto extraído do arquivo. A formatação original não é preservada.";
    const text = Array.from(documentData.text);
    const ranges = items.map((item) => {
      const span = item.evidence || item.span || item;
      const quote = typeof item.text === "string" ? item.text : item.quote;
      if (!Number.isInteger(span.start) || !Number.isInteger(span.end) || span.start < 0 ||
          span.end <= span.start || span.end > text.length || typeof quote !== "string" ||
          text.slice(span.start, span.end).join("") !== quote) return null;
      return [span.start, span.end];
    }).filter(Boolean).sort((a, b) => a[0] - b[0]);
    const content = node("pre", undefined, "file-viewer-text");
    let offset = 0;
    for (const [start, end] of ranges) {
      if (start < offset) continue;
      content.append(document.createTextNode(text.slice(offset, start).join("")));
      content.append(node("mark", text.slice(start, end).join("")));
      offset = end;
    }
    content.append(document.createTextNode(text.slice(offset).join("")));
    $("file-viewer-content").append(content);
  } catch (error) {
    if (generation === viewerGeneration) $("file-viewer-status").textContent = error.message;
  }
}

function groupEvidenceFiles(evidence) {
  const files = new Map();
  for (const item of evidence) {
    if (!item || typeof item !== "object") continue;
    const span = item.evidence || item.span || item;
    const revision = typeof span.document_revision_id === "string" ? span.document_revision_id : "";
    const name = typeof item.document === "string" && item.document ? item.document : typeof item.name === "string" && item.name ? item.name : "Arquivo não identificado";
    const temporary = item.scope === "turn" || !/^[0-9a-f]{64}$/.test(revision);
    const key = `${temporary ? "turn" : "workspace"}:${revision || name}`;
    if (!files.has(key)) files.set(key, {name, revision, temporary, items: []});
    files.get(key).items.push(item);
  }
  return files;
}

function renderEvidence(parent, metadata, sourcePrefix) {
  if (!metadata || typeof metadata !== "object") return;
  if (Array.isArray(metadata.gaps) && metadata.gaps.length) {
    const list = node("ul");
    for (const gap of metadata.gaps) if (typeof gap === "string") list.append(node("li", gap));
    if (list.childNodes.length) {
      const gapBlock = node("div", undefined, "evidence");
      gapBlock.append(node("strong", "Lacunas identificadas"), list);
      parent.append(gapBlock);
    }
  }
  const evidence = Array.isArray(metadata.sources) ? metadata.sources : Array.isArray(metadata.evidence) ? metadata.evidence : [];
  if (!evidence.length) return;
  const files = groupEvidenceFiles(evidence);
  const details = node("details", undefined, "evidence evidence-bundle");
  const fileCount = files.size;
  details.append(node("summary", `Fontes e evidências · ${fileCount} ${fileCount === 1 ? "arquivo" : "arquivos"} · ${evidence.length} ${evidence.length === 1 ? "trecho" : "trechos"}`));
  if (files.size) {
    const list = node("div", undefined, "consulted-files-list");
    for (const file of files.values()) {
      const button = node("button", undefined, "consulted-file"); button.type = "button";
      button.append(actionIcon("M6 3.5h8l4 4V20H6zM14 3.5v4h4M9 12h6M9 15h6"), node("span", file.name, "consulted-file-name"));
      button.setAttribute("aria-label", `Visualizar ${file.name}${file.temporary ? ", trecho temporário" : ""}`);
      button.addEventListener("click", () => openFileViewer(file.name, file.revision, file.items, file.temporary, button));
      list.append(button);
    }
    details.append(list);
  }
  for (const [index, item] of evidence.entries()) {
    if (!item || typeof item !== "object") continue;
    const box = node("div", undefined, "source");
    box.id = `${sourcePrefix}-${index}`;
    box.tabIndex = -1;
    const span = item.evidence && typeof item.evidence === "object" ? item.evidence : item.span && typeof item.span === "object" ? item.span : item;
    const title = typeof item.document === "string" ? item.document : typeof item.name === "string" ? item.name : typeof span.document_revision_id === "string" ? span.document_revision_id : `Fonte ${index + 1}`;
    box.append(node("strong", title));
    const text = typeof item.text === "string" ? item.text : typeof item.quote === "string" ? item.quote : "";
    if (text) box.append(node("span", text));
    const relatedClaims = (Array.isArray(metadata.claims) ? metadata.claims : []).filter((claim) =>
      typeof span.evidence_id === "string" && typeof claim?.text === "string" && Array.isArray(claim.evidence) &&
      claim.evidence.some((reference) => reference?.evidence_id === span.evidence_id));
    if (relatedClaims.length) {
      const supports = node("details", undefined, "source-claims");
      supports.append(node("summary", "Afirmações relacionadas"));
      const list = node("ul");
      for (const claim of relatedClaims) list.append(node("li", claim.text));
      supports.append(list); box.append(supports);
    }
    if (typeof span.evidence_id === "string" || (Number.isInteger(span.start) && Number.isInteger(span.end))) {
      const provenance = node("details", undefined, "source-provenance");
      provenance.append(node("summary", "Detalhes da evidência"));
      if (typeof span.evidence_id === "string") provenance.append(node("div", `Evidência: ${span.evidence_id}`));
      if (Number.isInteger(span.start) && Number.isInteger(span.end)) provenance.append(node("div", `Caracteres: [${span.start}, ${span.end})`));
      box.append(provenance);
    }
    details.append(box);
  }
  parent.append(details);
}

function renderDependencyVisuals(parent, metadata, sourcePrefix) {
  if (!Array.isArray(metadata.visuals) || !Array.isArray(metadata.sources)) return;
  for (const visual of metadata.visuals) {
    if (!visual || visual.type !== "candidate_dependencies" || !Array.isArray(visual.nodes) ||
        !Array.isArray(visual.edges) || visual.nodes.length > 10 || visual.edges.length > 5) continue;
    const nodes = new Map();
    for (const item of visual.nodes) {
      if (item && typeof item.id === "string" && typeof item.label === "string" && item.label.length <= 512)
        nodes.set(item.id, item.label);
    }
    const diagram = node("div", undefined, "dependency-diagram");
    for (const edge of visual.edges) {
      if (!edge || edge.relation !== "REQUIRES" || !nodes.has(edge.source) || !nodes.has(edge.target)) continue;
      const sourceIndex = metadata.sources.findIndex((item) => item && item.evidence && item.evidence.evidence_id === edge.evidence_id);
      if (sourceIndex < 0) continue;
      const row = node("div", undefined, "dependency-row");
      row.append(node("span", nodes.get(edge.source), "dependency-node"),
                 node("span", "requer →", "dependency-arrow"),
                 node("span", nodes.get(edge.target), "dependency-node"));
      const link = node("button", metadata.sources[sourceIndex].document || "Ver evidência", "dependency-source");
      link.type = "button";
      link.addEventListener("click", () => {
        const target = document.getElementById(`${sourcePrefix}-${sourceIndex}`);
        if (!target) return;
        const details = target.closest("details");
        if (details) details.open = true;
        target.scrollIntoView({block: "center"}); target.focus({preventScroll: true});
      });
      row.append(link); diagram.append(row);
    }
    if (diagram.childNodes.length) {
      const details = node("details", undefined, "evidence");
      details.append(node("summary", "Dependências candidatas"),
                     node("p", "Relações textuais não validadas; a seta aponta para o requisito, não indica ordem."), diagram);
      parent.append(details);
    }
  }
}

function beginInlineEdit(article, body, content, actions, message, trigger) {
  const existing = document.querySelector(".inline-editor textarea");
  if (existing) { existing.focus(); return; }
  const conversation = state.current;
  const form = node("form", undefined, "inline-editor");
  const input = node("textarea");
  input.value = message.content; input.maxLength = 4000; input.rows = 3; input.required = true;
  input.setAttribute("aria-label", "Editar mensagem");
  const buttons = node("div", undefined, "inline-editor-actions");
  const cancel = node("button", "Cancelar", "inline-cancel"); cancel.type = "button";
  const send = node("button", "Enviar", "inline-send"); send.type = "submit";
  const error = node("p", undefined, "inline-editor-error"); error.setAttribute("role", "status");
  buttons.append(cancel, send); form.append(input);
  if (message.needsAttachments) form.append(node("p", "Esta mensagem usou anexos temporários. Anexe-os novamente no campo abaixo antes de enviar.", "inline-editor-note"));
  form.append(error, buttons);
  content.hidden = true; actions.hidden = true; article.classList.add("is-editing");
  body.append(form); input.focus(); input.setSelectionRange(input.value.length, input.value.length);
  function close() {
    form.remove(); article.classList.remove("is-editing"); content.hidden = false; actions.hidden = false;
    trigger.focus();
  }
  cancel.addEventListener("click", close);
  input.addEventListener("keydown", (event) => { if (event.key === "Escape") { event.preventDefault(); close(); } });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const edited = input.value.trim();
    if (!edited || !requireIdle()) return;
    if (!state.aiEnabled) { error.textContent = "Configure os modelos antes de enviar."; return; }
    if (message.needsAttachments && !state.attachments.length) { error.textContent = "Anexe novamente os arquivos antes de enviar."; return; }
    send.disabled = true; cancel.disabled = true; input.disabled = true; error.textContent = "";
    try {
      const result = await request(conversationPath(conversation, "/branch"), {message_id: message.id, mode: "edit"});
      if (!result.id) throw new Error("Não foi possível criar uma ramificação.");
      await refreshList();
      if (state.current !== conversation) { status("Edição criada em uma nova conversa; selecione-a para continuar."); return; }
      const draft = $("chat-input").value, draftAttachments = state.attachments;
      if (!await openConversation(result.id, {preserveDraft: true})) throw new Error("Não foi possível abrir a nova conversa.");
      $("chat-input").value = edited; state.attachments = message.needsAttachments ? draftAttachments : [];
      $("composer").requestSubmit();
      $("chat-input").value = draft; resizeChatInput(); state.attachments = message.needsAttachments ? [] : draftAttachments; renderAttachments();
    } catch (err) {
      error.textContent = err.message;
      send.disabled = false; cancel.disabled = false; input.disabled = false; input.focus();
    }
  });
}

function appendMessage(message) {
  if (!message || !["user", "assistant"].includes(message.role) || typeof message.content !== "string") return;
  const article = node("article", undefined, `message ${message.role}`);
  article.setAttribute("aria-label", message.role === "user" ? "Sua mensagem" : "Resposta do Lilypad");
  const body = node("div", undefined, "message-body");
  const heading = node("div", undefined, "message-heading");
  if (Number.isInteger(message.id)) {
    const mode = message.role === "user" ? "edit" : "regenerate";
    const branch = node("button", undefined, "copy");
    branch.type = "button";
    branch.setAttribute("aria-label", mode === "edit" ? "Editar em uma nova conversa" : "Regenerar em uma nova conversa");
    if (mode === "edit") {
      branch.title = "Editar mensagem";
      branch.append(actionIcon("M4 20l4-.8L19 8.2 15.8 5 4.8 16 4 20ZM14.5 6.3l3.2 3.2"));
    } else {
      branch.title = "Regenerar resposta";
      branch.append(actionIcon("M20 7v5h-5M4 17v-5h5M5.5 9a7 7 0 0 1 11.8-2L20 12M4 12l2.7 5a7 7 0 0 0 11.8-2"));
    }
    branch.addEventListener("click", async () => {
      if (!requireIdle() || !state.current) return;
      if (mode === "edit") { beginInlineEdit(article, body, content, heading, message, branch); return; }
      try {
        const result = await request(conversationPath(state.current, "/branch"), {message_id: message.id, mode});
        if (!result.id || typeof result.message !== "string") throw new Error("Não foi possível criar uma ramificação.");
        await refreshList();
        if (!await openConversation(result.id)) return;
        $("chat-input").value = result.message;
        resizeChatInput();
        $("chat-input").focus();
        if (state.aiEnabled) $("composer").requestSubmit();
        else status("Nova conversa criada. Configure um modelo para enviar.");
      } catch (error) { status(error.message, true); }
    });
    heading.append(branch);
  }
  if (message.role === "assistant") {
    const copy = node("button", undefined, "copy"); copy.type = "button";
    copy.setAttribute("aria-label", "Copiar resposta"); copy.title = "Copiar resposta";
    copy.append(actionIcon("M8 8h11v13H8zM16 8V4H4v13h4"));
    copy.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(message.content); status("Resposta copiada."); }
      catch (_) { status("Não foi possível copiar a resposta.", true); }
    });
    heading.append(copy);
  }
  const content = node("div", undefined, "content");
  const prefix = `source-${++messageSequence}`;
  const metadata = message.metadata && typeof message.metadata === "object" ? message.metadata : {};
  const sources = Array.isArray(metadata.sources) ? metadata.sources : [];
  renderText(content, message.content);
  if (message.role === "assistant") {
    let activities = metadata.activities;
    if (Array.isArray(activities) && activities.length === 1 &&
        ["hybrid_search", "lexical_search"].includes(activities[0]?.tool) &&
        !Array.isArray(activities[0]?.source_names) && sources.length) {
      const names = sources.map((source) => source?.document).filter((name) => typeof name === "string" && name);
      if (names.length) activities = [{...activities[0], source_names: [...new Set(names)]}];
    }
    renderActivities(body, activities);
  }
  body.append(content);
  if (message.role === "assistant") {
    renderDependencyVisuals(body, metadata, prefix);
    renderEvidence(body, message.metadata, prefix);
  }
  if (heading.childNodes.length) body.append(heading);
  if (message.role === "assistant") article.append(createFrogSlot());
  article.append(body); $("messages").append(article);
  if (message.role === "assistant") activateFrog(article.querySelector(".frog-slot"));
  $("welcome").hidden = true;
  return article;
}

async function openConversation(id, {preserveDraft = false} = {}) {
  if (!$("file-viewer").hidden) closeFileViewer();
  try {
    const data = await request(conversationPath(id));
    if (!Array.isArray(data.messages)) throw new Error("Conversa indisponível.");
    state.current = id;
    showChat();
    if (!preserveDraft) { state.attachments = []; renderAttachments(); }
    $("conversation-title").textContent = data.title || "Nova conversa";
    $("messages").replaceChildren(); $("welcome").hidden = data.messages.length > 0;
    data.messages.forEach((message, index) => appendMessage({
      ...message,
      needsAttachments: message.role === "user" && Boolean(data.messages[index + 1]?.metadata?.temporary_attachments),
    }));
    if (!data.messages.some((message) => message.role === "assistant")) {
      activateFrog(null);
      if (!data.messages.length) showWelcomeFrog();
    }
    renderList(); $("thread").scrollTop = $("thread").scrollHeight;
    status("");
    return true;
  } catch (error) { status(error.message, true); return false; }
}

async function createConversation() {
  if (!$("file-viewer").hidden) closeFileViewer();
  const data = await request("/api/conversations", {});
  if (typeof data.id !== "string" || !data.id) throw new Error("Não foi possível criar a conversa.");
  state.current = data.id;
  activateFrog(null);
  $("conversation-title").textContent = "Nova conversa";
  $("messages").replaceChildren(); $("welcome").hidden = false;
  if (!state.busy) showWelcomeFrog();
  await refreshList();
  return data.id;
}

$("chat-search").addEventListener("input", renderList);
$("account-toggle").addEventListener("click", () => {
  const expanded = $("account-toggle").getAttribute("aria-expanded") === "true";
  $("account-toggle").setAttribute("aria-expanded", String(!expanded));
  $("account-actions").hidden = expanded;
});
$("model-settings-nav").addEventListener("click", () => { $("model-dialog").showModal(); refreshChatGPT(); });
$("new-chat").addEventListener("click", async () => {
  if (!requireIdle()) return;
  try { showChat(); await createConversation(); state.attachments = []; renderAttachments(); status(""); $("chat-input").focus(); }
  catch (error) { status(error.message, true); }
});

function renderAttachments() {
  const list = $("attachments"); list.replaceChildren();
  for (const [index, item] of state.attachments.entries()) {
    const row = node("li"), remove = node("button", "×", "remove-attachment");
    remove.type = "button"; remove.setAttribute("aria-label", `Remover anexo ${item.name}`);
    remove.disabled = state.readingAttachments;
    remove.addEventListener("click", () => {
      if (state.readingAttachments) return;
      state.attachments.splice(index, 1); renderAttachments();
    });
    const icon = node("span", item.name.split(".").pop().toUpperCase(), "attachment-icon");
    icon.setAttribute("aria-hidden", "true");
    row.append(icon, node("span", item.name, "attachment-name"), remove); list.append(row);
  }
}

$("attach").addEventListener("click", () => { if (!state.readingAttachments) $("chat-files").click(); });
$("chat-files").addEventListener("change", async (event) => {
  const input = event.target, files = Array.from(input.files || []);
  if (!files.length || state.readingAttachments) { input.value = ""; return; }
  state.readingAttachments = true; if (!state.busy) $("send").disabled = true; $("attach").disabled = true; renderAttachments();
  try {
    if (state.attachments.length + files.length > 3) throw new Error("Selecione no máximo 3 arquivos por turno.");
    let total = state.attachments.reduce((sum, item) => sum + item.size, 0);
    const added = [];
    for (const file of files) {
      const text = await window.NexusFiles.extract(file, request);
      const size = new TextEncoder().encode(text).length;
      total += size;
      if (total > 100_000) throw new Error("O texto extraído dos anexos excede 100 KB no total.");
      added.push({name: file.name, text, size});
    }
    state.attachments.push(...added);
    status("Arquivos anexados somente para este turno.");
  } catch (error) {
    status(error instanceof TypeError ? "O arquivo precisa estar codificado em UTF-8 válido." : error.message, true);
  } finally {
    state.readingAttachments = false; input.value = ""; $("send").disabled = false; $("attach").disabled = false; renderAttachments();
  }
});
function resizeChatInput() {
  const input = $("chat-input");
  input.style.height = "auto";
  input.style.height = `${input.scrollHeight}px`;
}
$("chat-input").addEventListener("input", resizeChatInput);
window.addEventListener("resize", resizeChatInput);

$("chat-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!state.busy) $("composer").requestSubmit();
  }
});
$("send").addEventListener("click", () => {
  if (state.busy) {
    status("Interrupção solicitada; uma chamada em andamento pode continuar até o tempo limite.");
    state.controller?.abort();
  }
});

async function streamTurn(id, message, attachments, onEvent, signal) {
  const response = await fetch(conversationPath(id, "/stream"), {
    method: "POST", headers: {"Content-Type": "application/json", "X-Nexus-Token": state.token},
    body: JSON.stringify({message, attachments}), signal,
  });
  if (!response.ok) {
    let data = {};
    try { data = await response.json(); } catch (_) { /* generic error below */ }
    throw new Error(typeof data.error === "string" ? data.error : "Não foi possível iniciar a conversa.");
  }
  if (!response.body || !response.headers.get("Content-Type")?.includes("text/event-stream")) {
    throw new Error("Resposta de streaming indisponível.");
  }
  const reader = response.body.getReader(), decoder = new TextDecoder("utf-8", {fatal: true});
  let buffer = "", completed = null;
  try {
    while (true) {
      const chunk = await reader.read();
      buffer += decoder.decode(chunk.value || new Uint8Array(), {stream: !chunk.done});
      if (buffer.length > 200_000) throw new Error("Evento de resposta excedeu o limite.");
      let delimiter;
      while ((delimiter = buffer.indexOf("\n\n")) >= 0) {
        const frame = buffer.slice(0, delimiter); buffer = buffer.slice(delimiter + 2);
        const data = frame.split("\n").filter((line) => line.startsWith("data: ")).map((line) => line.slice(6)).join("\n");
        if (!data) continue;
        let event;
        try { event = JSON.parse(data); } catch (_) { throw new Error("Evento de resposta inválido."); }
        if (!event || typeof event !== "object" || typeof event.type !== "string") throw new Error("Evento de resposta inválido.");
        if (event.type === "error") throw new Error(typeof event.message === "string" ? event.message : "Falha na resposta.");
        if (event.type === "completed") { completed = event; break; }
        onEvent(event);
      }
      if (completed || chunk.done) break;
    }
  } finally { reader.releaseLock(); }
  if (!completed || !completed.user_message || !completed.assistant_message) throw new Error("Resposta interrompida antes da conclusão.");
  return completed;
}

function createActivityIndicator() {
  const container = node("div", undefined, "agent-progress");
  const header = node("div", undefined, "agent-progress-header");
  const pulse = node("span", undefined, "agent-pulse");
  pulse.setAttribute("aria-hidden", "true");
  const label = node("span", "Pensando", "agent-progress-label");
  label.setAttribute("role", "status"); label.setAttribute("aria-live", "polite");
  header.append(pulse, label);
  const log = node("div", undefined, "live-activity-log");
  container.append(header, log);
  const observed = [];
  let finishing = null;
  return {
    element: container,
    update(event) {
      if (event.type === "activity_started") {
        observed.push({tool: event.tool, query: event.query, running: true});
      } else if (event.type === "activity_completed") {
        const entry = [...observed].reverse().find((item) => item.tool === event.tool && item.running);
        if (entry && Number.isInteger(event.results) && event.results >= 0) entry.results = event.results;
        if (entry && Array.isArray(event.source_names)) entry.source_names = event.source_names;
        if (entry && event.sources_unresolved === true) entry.sources_unresolved = true;
        if (entry) entry.running = false;
      }
      const wasOpen = log.querySelector("details")?.open ?? true;
      const openRows = [...log.querySelectorAll(".activity-row")].map((row) => row.open);
      header.hidden = observed.length > 0;
      log.replaceChildren();
      renderActivities(log, observed, {live: true, expanded: wasOpen, openRows});
      return observed.some((item) => item.running);
    },
    finish() {
      if (!finishing) {
        container.classList.add("is-leaving");
        const duration = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 180;
        finishing = new Promise((resolve) => setTimeout(() => { container.hidden = true; resolve(); }, duration));
      }
      return finishing;
    },
  };
}

$("composer").addEventListener("submit", async (event) => {
  event.preventDefault();
  const message = $("chat-input").value.trim();
  if (!message || state.busy || state.readingAttachments) return;
  if (!state.aiEnabled) { status("Configure os modelos no seletor antes de conversar.", true); return; }
  const submittedAttachments = state.attachments;
  const attachments = submittedAttachments.map(({name, text}) => ({name, text}));
  $("chat-input").value = "";
  resizeChatInput();
  state.attachments = [];
  state.controller = new AbortController();
  setBusy(true);
  let pendingUser = null, pendingAssistant = null;
  try {
    const id = state.current || await createConversation();
    pendingUser = appendMessage({role: "user", content: message});
    pendingAssistant = node("article", undefined, "message assistant");
    pendingAssistant.setAttribute("aria-label", "Resposta do Lilypad");
    pendingAssistant.setAttribute("aria-busy", "true");
    const body = node("div", undefined, "message-body");
    const activity = createActivityIndicator(), content = node("div", undefined, "content");
    body.append(activity.element, content); pendingAssistant.append(createFrogSlot(), body); $("messages").append(pendingAssistant);
    activateFrog(pendingAssistant.querySelector(".frog-slot"), "thinking");
    status("");
    $("thread").scrollTop = $("thread").scrollHeight;
    let receivedText = false;
    const result = await streamTurn(id, message, attachments, (item) => {
      const thread = $("thread");
      const nearBottom = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 100;
      if (item.type === "answer_delta" && typeof item.text === "string") {
        if (!receivedText) {
          receivedText = true;
          content.classList.add("answer-reveal");
        }
        content.textContent += item.text;
      } else if ((item.type === "activity_started" || item.type === "activity_completed") && typeof item.tool === "string") {
        setFrogState(activity.update(item) ? "working" : "thinking");
      }
      if (nearBottom) thread.scrollTop = thread.scrollHeight;
    }, state.controller.signal);
    await activity.finish();
    pendingUser.remove(); pendingUser = null; pendingAssistant.remove(); pendingAssistant = null;
    appendMessage(result.user_message);
    const finalAnswer = appendMessage(result.assistant_message);
    setFrogState("done");
    if (!receivedText) finalAnswer?.querySelector(".content")?.classList.add("answer-reveal");
    $("thread").scrollTop = $("thread").scrollHeight;
    await refreshList();
    const current = state.conversations.find((item) => item.id === id);
    if (current && $("sources-view").hidden) $("conversation-title").textContent = current.title || "Nova conversa";
    status("");
  } catch (error) {
    if (pendingUser) pendingUser.remove();
    if (pendingAssistant) pendingAssistant.remove();
    if (!$("chat-input").value && state.attachments.length === 0 && !state.readingAttachments) {
      $("chat-input").value = message;
      resizeChatInput();
      state.attachments = submittedAttachments;
      renderAttachments();
    }
    $("welcome").hidden = $("messages").childNodes.length > 0;
    restoreLatestFrog();
    status(error.name === "AbortError"
      ? "Interrupção solicitada. A chamada em andamento pode continuar até o tempo limite; atualize o histórico para confirmar o resultado."
      : error.message, error.name !== "AbortError");
  }
  finally { state.controller = null; setBusy(false); }
});

let sessionInfo = null;
let indexPollTimer = null, indexPollVersion = 0;
function updateIndexStatus(info) {
  const version = ++indexPollVersion;
  const kind = info?.state || "idle", own = kind === "queued" || kind === "indexing", active = own || Boolean(info?.busy_elsewhere);
  const paused = kind === "paused";
  const seconds = info?.elapsed_seconds ?? 0;
  const elapsed = Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
  const stage = info?.document ? info.position + " de " + info.total + " · " + info.document :
    info?.phase === "graph" ? "Consolidando o grafo" : kind === "queued" ? "Na fila" : "Preparando fontes";
  const action = $("atlas-build");
  const controls = own ? ["pause", "Pausar"] : paused ? ["resume", "Continuar indexação"] :
    kind === "waiting" ? ["start", "Iniciar indexação"] : kind === "error" ? ["retry", "Tentar novamente"] : null;
  action.hidden = !controls;
  action.dataset.action = controls?.[0] || "";
  action.textContent = controls?.[1] || "";
  const label = own || paused ? (paused ? "Pausado · " : "") + stage + " · " + elapsed :
    kind === "waiting" ? "Fontes disponíveis para indexação" :
    kind === "ready" ? "Atlas atualizado" :
    kind === "error" ? info.error || "Não foi possível construir o Atlas." : "Adicione documentos à biblioteca para começar.";
  $("atlas-build-status").textContent = label;
  $("index-notice").hidden = !controls;
  $("index-notice-text").textContent = label;
  clearTimeout(indexPollTimer); indexPollTimer = null;
  if (active) {
    const expectedProject = projectId;
    indexPollTimer = setTimeout(async () => {
      try {
        const current = await request("/api/index/status");
        if (projectId !== expectedProject || version !== indexPollVersion) return;
        updateIndexStatus(current);
        if (!["queued", "indexing"].includes(current.state) && !current.busy_elsewhere) {
          await refreshSession();
          if (!$('atlas-view').hidden) await refreshAtlas();
          await refreshSuggestions();
        }
      } catch (_) { if (projectId === expectedProject && version === indexPollVersion) indexPollTimer = setTimeout(() => updateIndexStatus(info), 3000); }
    }, 1500);
  }
}
$("index-open-atlas").addEventListener("click", () => showAtlas());
$("atlas-build").addEventListener("click", async () => {
  const button = $("atlas-build"), action = button.dataset.action;
  if (!action || button.disabled) return;
  const expected = projectId;
  button.disabled = true;
  ++indexPollVersion;
  clearTimeout(indexPollTimer);
  try {
    const result = await request("/api/index/" + action, {});
    if (projectId === expected) updateIndexStatus(result.indexing);
  } catch (error) {
    if (projectId === expected) {
      try { updateIndexStatus(await request("/api/index/status")); } catch (_) {}
      $("atlas-build-status").textContent = error.message;
    }
  } finally { button.disabled = false; }
});
function setPagePath(path) {
  if (window.location.pathname !== path) history.pushState(null, "", path);
}
function showChat({updatePath = true} = {}) {
  if (updatePath) setPagePath("/");
  $("provider-notice").hidden = state.aiEnabled;
  $("topbar").hidden = false;
  $("topbar").classList.add("chat-topbar");
  $("sources-view").hidden = true;
  $("atlas-view").hidden = true;
  $("thread").hidden = false;
  $("compose-wrap").hidden = false;
  resizeChatInput();
  $("back-chat").hidden = true;
  $("sources-nav").removeAttribute("aria-current");
  $("atlas-nav").removeAttribute("aria-current");
  const current = state.conversations.find((item) => item.id === state.current);
  $("conversation-title").textContent = current?.title || "Nova conversa";
}
function renderSources(documents) {
  const list = $("source-list"); list.replaceChildren();
  $("source-count").textContent = `${documents.length} ${documents.length === 1 ? "arquivo" : "arquivos"}`;
  if (!documents.length) list.append(node("li", "Nenhuma fonte adicionada.", "source-empty"));
  for (const doc of documents) {
    const row = node("li", undefined, "source-item");
    const extension = doc.name.split(".").pop().toUpperCase();
    const icon = node("span", extension.length <= 4 ? extension : "ARQ", "source-icon"); icon.setAttribute("aria-hidden", "true");
    const info = node("span", undefined, "source-info"); info.append(node("strong", doc.name), node("small", `${doc.chunks} ${doc.chunks === 1 ? "trecho" : "trechos"}`));
    const open = node("button", undefined, "source-open");
    open.type = "button";
    open.title = doc.name;
    open.setAttribute("aria-label", "Abrir " + doc.name);
    open.setAttribute("aria-controls", "file-viewer");
    icon.dataset.format = extension;
    open.append(icon, info);
    open.addEventListener("click", () => {
      openFileViewer(doc.name, doc.revision_id, [], false, open);
      if (!viewerMaximized) {
        const width = Math.min(620, window.innerWidth <= 740 ? window.innerWidth - 24 : Math.max(360, window.innerWidth * .39));
        placeFileViewer(window.innerWidth - width - 12, 12, width, window.innerHeight - 24);
      }
      $("file-viewer-content").scrollTop = 0;
    });
    const replace = node("button", undefined, "source-remove source-update");
    replace.append(actionIcon("M20 11a8 8 0 1 0-2 6M20 4v7h-7"));
    replace.type = "button"; replace.title = `Atualizar ${doc.name}`;
    replace.setAttribute("aria-label", `Atualizar ${doc.name} com outro arquivo`);
    replace.addEventListener("click", () => {
      if (!requireIdle()) return;
      const picker = document.createElement("input"); picker.type = "file"; picker.accept = ".txt,.md,.csv,.tsv,.pdf,.docx";
      picker.addEventListener("change", async () => {
        const file = picker.files?.[0]; if (!file) return;
        state.uploadingSources = true; replace.disabled = true;
        $("source-status").textContent = `Atualizando “${doc.name}”…`;
        try {
          const text = await window.NexusFiles.extract(file, request);
          const result = await request("/api/documents/replace", {node_id: doc.node_id, name: file.name, text, corpus_fingerprint: sessionInfo.corpus_fingerprint});
          updateIndexStatus(result.indexing);
          await refreshSession(); await refreshSuggestions();
          $("source-status").textContent = result.indexing?.state === "idle" ? `“${file.name}” foi atualizado.` : `“${file.name}” atualizado na biblioteca.`;
        } catch (error) { $("source-status").textContent = error.message; }
        finally { state.uploadingSources = false; replace.disabled = false; }
      });
      picker.click();
    });
    const remove = node("button", undefined, "source-remove");
    remove.type = "button"; remove.setAttribute("aria-label", `Excluir ${doc.name}`);
    remove.title = `Excluir ${doc.name}`;
    remove.append(actionIcon("M4 7h16M9 7V4h6v3M7 7l1 12h8l1-12M10 11v5M14 11v5"));
    remove.addEventListener("click", async () => {
      if (!requireIdle()) return;
      if (!window.confirm(`Excluir “${doc.name}” das fontes? Respostas anteriores relacionadas às fontes ficarão indisponíveis.`)) return;
      remove.disabled = true;
      try {
        const result = await request("/api/documents/remove", {revision_id: doc.revision_id, corpus_fingerprint: sessionInfo.corpus_fingerprint});
        updateIndexStatus(result.indexing);
        await refreshSession(); await refreshSuggestions();
        $("source-status").textContent = result.indexing?.state === "idle" ? `“${doc.name}” foi removido das fontes.` : `“${doc.name}” removido da biblioteca.`;
      } catch (error) {
        $("source-status").textContent = error.message;
        try { await refreshSession(); } catch (_) { /* preserve the deletion error */ }
      } finally { remove.disabled = false; }
    });
    row.append(open, replace, remove); list.append(row);
  }
}
function setSourceView(view) {
  const grid = view === "grid";
  $("source-list").classList.toggle("is-grid", grid);
  $("source-view-grid").setAttribute("aria-pressed", String(grid));
  $("source-view-list").setAttribute("aria-pressed", String(!grid));
}
$("source-view-grid").addEventListener("click", () => setSourceView("grid"));
$("source-view-list").addEventListener("click", () => setSourceView("list"));
async function refreshSession() {
  sessionInfo = await request("/api/session");
  updateIndexStatus(sessionInfo.indexing);
  state.aiEnabled = Boolean(sessionInfo.ai_enabled);
  $("provider-notice").hidden = state.aiEnabled;
  $("provider-notice").textContent = state.aiEnabled ? "" : "Selecione um modelo de IA para começar.";
  $("model-name").textContent = sessionInfo.ai_models?.[0] || (state.aiEnabled ? "Modelo configurado" : "Selecionar modelos");
  $("chatgpt-plan-indicator").hidden = !(state.aiEnabled && sessionInfo.ai_provider === "chatgpt");
  renderSources(sessionInfo.documents || []);
  if (viewerRevision && !(sessionInfo.documents || []).some((doc) => doc.revision_id === viewerRevision)) closeFileViewer();
}
async function refreshSuggestions() {
  const data = await request("/api/suggestions");
  $("suggestions").replaceChildren();
  if (!Array.isArray(data.suggestions)) return;
  for (const value of data.suggestions.slice(0, 3)) {
    if (typeof value !== "string" || value.length > 1000) continue;
    const button = node("button", value, "suggestion");
    button.type = "button";
    button.addEventListener("click", () => { $("chat-input").value = value; resizeChatInput(); $("chat-input").focus(); });
    $("suggestions").append(button);
  }
}
async function showSources({updatePath = true} = {}) {
  if (state.readingAttachments) return;
  if (!$("file-viewer").hidden) closeFileViewer();
  try {
    if (!state.busy) await refreshSession();
    $("thread").hidden = true; $("compose-wrap").hidden = true; $("sources-view").hidden = false; $("atlas-view").hidden = true;
    $("provider-notice").hidden = true;
    $("topbar").hidden = false; $("topbar").classList.remove("chat-topbar");
    $("back-chat").hidden = false; $("conversation-title").textContent = "Fontes";
    $("sources-nav").setAttribute("aria-current", "page"); $("atlas-nav").removeAttribute("aria-current"); $("sources-heading").focus();
    if (updatePath) setPagePath("/fontes");
  } catch (error) { status(error.message, true); }
}
$("sources-nav").addEventListener("click", () => showSources());
async function refreshAtlas() {
  const button = $("atlas-refresh");
  button.disabled = true;
  $("atlas-count").textContent = "Construindo mapa…";
  window.NexusAtlas.clear();
  try { const data = await request("/api/atlas", {}); updateIndexStatus(data.indexing); await window.NexusAtlas.render(data); }
  catch (error) { window.NexusAtlas.error(error.message); }
  finally { button.disabled = false; }
}
async function showAtlas({updatePath = true} = {}) {
  if (!requireIdle()) return;
  if (!$("file-viewer").hidden) closeFileViewer();
  $("thread").hidden = true; $("compose-wrap").hidden = true; $("sources-view").hidden = true; $("atlas-view").hidden = false;
  $("provider-notice").hidden = true;
  $("topbar").hidden = false; $("topbar").classList.remove("chat-topbar"); $("back-chat").hidden = false; $("conversation-title").textContent = "Mapa do conhecimento";
  $("sources-nav").removeAttribute("aria-current"); $("atlas-nav").setAttribute("aria-current", "page"); $("atlas-heading").focus();
  if (updatePath) setPagePath("/mapa");
  await refreshAtlas();
}
$("atlas-nav").addEventListener("click", () => showAtlas());
window.addEventListener("popstate", () => {
  if (window.location.pathname === "/fontes") showSources({updatePath: false});
  else if (window.location.pathname === "/mapa") showAtlas({updatePath: false});
  else showChat({updatePath: false});
});
window.addEventListener("nexus-atlas-refresh", refreshAtlas);
$("composer-sources").addEventListener("click", () => $("sources-nav").click());
$("back-chat").addEventListener("click", async () => {
  if (state.busy) showChat();
  else if (state.current) await openConversation(state.current, {preserveDraft: true});
  else showChat();
});
$("source-upload").addEventListener("click", () => { if (requireIdle()) $("source-files").click(); });
$("source-upload-card").addEventListener("click", () => { if (requireIdle()) $("source-files").click(); });
async function uploadSources(files) {
  if (!files.length || !requireIdle()) return;
  const input = $("source-files"); let added = 0;
  state.uploadingSources = true;
  input.disabled = true;
  $("source-upload").disabled = true;
  $("source-upload-card").disabled = true;
  $("source-status").textContent = "Carregando arquivos…";
  try {
    for (const file of files) {
      const text = await window.NexusFiles.extract(file, request);
      const result = await request("/api/documents", {name: file.name, text}); updateIndexStatus(result.indexing); added++;
      if (added < files.length) await refreshSession();
    }
    $("source-status").textContent = added ? `${added} arquivo(s) disponível(is) na biblioteca.` : "";
  } catch (error) { $("source-status").textContent = `${added ? `${added} arquivo(s) adicionado(s). ` : ""}${error instanceof TypeError ? "Arquivo não é UTF-8 válido." : error.message}`; }
  finally {
    input.value = ""; input.disabled = false;
    $("source-upload").disabled = false; $("source-upload-card").disabled = false;
    try { await refreshSession(); await refreshSuggestions(); } catch (error) { $("source-status").textContent = error.message; }
    state.uploadingSources = false;
  }
}
$("source-files").addEventListener("change", (event) => uploadSources(Array.from(event.target.files || [])));
let sourceDragDepth = 0;
const sourceView = $("sources-view");
const hasDraggedFiles = (event) => Array.from(event.dataTransfer?.types || []).includes("Files");
sourceView.addEventListener("dragenter", (event) => {
  if (!hasDraggedFiles(event)) return;
  event.preventDefault(); sourceDragDepth++; sourceView.classList.add("is-dragging");
});
sourceView.addEventListener("dragover", (event) => {
  if (!hasDraggedFiles(event)) return;
  event.preventDefault(); event.dataTransfer.dropEffect = state.uploadingSources ? "none" : "copy";
});
sourceView.addEventListener("dragleave", (event) => {
  if (!hasDraggedFiles(event)) return;
  sourceDragDepth = Math.max(0, sourceDragDepth - 1);
  if (!sourceDragDepth) sourceView.classList.remove("is-dragging");
});
sourceView.addEventListener("drop", (event) => {
  if (!hasDraggedFiles(event)) return;
  event.preventDefault(); sourceDragDepth = 0; sourceView.classList.remove("is-dragging");
  uploadSources(Array.from(event.dataTransfer.files));
});
window.addEventListener("dragover", (event) => { if (!sourceView.hidden && hasDraggedFiles(event)) event.preventDefault(); });
window.addEventListener("drop", (event) => {
  if (!sourceView.hidden && hasDraggedFiles(event)) {
    event.preventDefault(); sourceDragDepth = 0; sourceView.classList.remove("is-dragging");
  }
});
function positionModelPicker() {
  const anchor = $("model-open").getBoundingClientRect();
  const picker = $("model-picker");
  const width = Math.min(240, window.innerWidth - 16);
  picker.style.width = width + "px";
  picker.style.left = Math.max(8, Math.min(anchor.right - width, window.innerWidth - width - 8)) + "px";
  picker.style.bottom = (window.innerHeight - anchor.top + 6) + "px";
  picker.style.maxHeight = Math.max(40, anchor.top - 14) + "px";
}
$("model-open").addEventListener("click", async () => {
  if ($("model-picker").open) { $("model-picker").close(); return; }
  positionModelPicker();
  $("model-picker").show();
  $("model-open").setAttribute("aria-expanded", "true");
  $("picker-list").replaceChildren();
  $("picker-connect").hidden = true;
  $("picker-status").textContent = "Carregando modelos…";
  if (sessionInfo?.ai_provider === "codex_legacy") {
    try { const data = await request("/api/codex-legacy/models", {}); renderPicker(data.models); }
    catch (error) { $("picker-list").replaceChildren(); $("picker-status").textContent = error.message; }
  } else { await refreshChatGPT(); renderPicker(); }
});
$("model-picker").addEventListener("close", () => $("model-open").setAttribute("aria-expanded", "false"));
document.addEventListener("pointerdown", (event) => {
  if ($("model-picker").open && !$("model-picker").contains(event.target) && !$("model-open").contains(event.target)) $("model-picker").close();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && $("model-picker").open) { event.preventDefault(); $("model-picker").close(); $("model-open").focus(); }
});
window.addEventListener("resize", () => { if ($("model-picker").open) positionModelPicker(); });
window.addEventListener("scroll", () => { if ($("model-picker").open) positionModelPicker(); }, true);
$("picker-connect").addEventListener("click", () => { $("model-picker").close(); $("model-dialog").showModal(); });
$("connection-close").addEventListener("click", () => $("model-dialog").close());
$("connect-free").addEventListener("click", () => $("codex-legacy-connect").click());
$("connect-paid").addEventListener("click", () => beginChatGPTSignIn({newAccount: true}));
$("connection-disconnect").addEventListener("click", () => {
  if (sessionInfo?.ai_provider === "codex_legacy") $("codex-legacy-disconnect").click();
  else $("chatgpt-disconnect").click();
});
function renderPicker(codexModels = null) {
  const list = $("picker-list"); list.replaceChildren();
  const account = selectedChatGPTAccount();
  const codex = Array.isArray(codexModels);
  const models = codex ? codexModels : (Array.isArray(chatgptInfo?.models) ? chatgptInfo.models : []);
  const authorized = codex || !!account?.plan_authorized;
  $("picker-connect").hidden = authorized;
  $("picker-status").textContent = !authorized ? "Conecte sua conta para ver os modelos disponíveis." : models.length ? "" : "Não foi possível carregar modelos disponíveis. Tente novamente.";
  for (const model of models) {
    if (!model || typeof model.id !== "string" || typeof model.name !== "string") continue;
    const button = node("button"); button.type = "button"; button.className = "picker-option";
    const selected = (codex ? sessionInfo?.ai_models?.[0] : account?.selected_model) === model.id;
    button.setAttribute("aria-pressed", String(selected));
    const icon = $("model-icon-openai").cloneNode(true);
    icon.removeAttribute("id"); icon.removeAttribute("hidden"); icon.setAttribute("class", "picker-model-icon");
    const label = node("span", model.name, "picker-model-name");
    const check = node("span", selected ? "✓" : "", "picker-check"); check.setAttribute("aria-hidden", "true");
    button.append(icon, label, check);
    button.addEventListener("click", async () => {
      button.disabled = true; $("picker-status").textContent = "Selecionando modelo…";
      try { await request(codex ? "/api/codex-legacy/select" : "/api/chatgpt/models/select", {model: model.id}); await refreshSession(); if (!codex) await refreshChatGPT(); $("model-picker").close(); }
      catch (error) { $("picker-status").textContent = error.message; button.disabled = false; }
    });
    list.append(button);
  }
}
$("model-close").addEventListener("click", () => $("model-dialog").close());
function renderModelCatalog(catalog) {
  const currentModels = sessionInfo?.ai_provider === "openrouter" ? sessionInfo.ai_models : null;
  for (const [id, models, selected] of [["model-chat", catalog.chat_models, currentModels?.[0]], ["model-embedding", catalog.embedding_models, currentModels?.[1]]]) {
    const select = $(id); select.replaceChildren();
    for (const model of models) { const option = node("option", model.name + " (" + model.id + ")"); option.value = model.id; select.append(option); }
    if (!models.length) select.append(node("option", "Nenhum modelo disponível"));
    if (selected && models.some((model) => model.id === selected)) select.value = selected;
    select.disabled = !models.length;
  }
  $("model-save").disabled = $("model-chat").disabled || $("model-embedding").disabled;
}
async function loadModelCatalog() {
  const button = $("model-load"); button.disabled = true; $("model-message").textContent = "Carregando modelos de chat e embeddings…";
  try {
    const catalog = await request("/api/ai/models", {});
    renderModelCatalog(catalog);
    $("model-message").textContent = catalog.chat_models.length + " modelos de chat e " + catalog.embedding_models.length + " modelos de embeddings disponíveis.";
  } catch (error) { $("model-message").textContent = error.message; }
  finally { button.disabled = !sessionInfo?.api_key_configured; }
}
$("model-load").addEventListener("click", loadModelCatalog);
$("model-api-key").addEventListener("input", () => { $("model-connect").disabled = !$("model-api-key").value; });
$("model-connect").addEventListener("click", async () => {
  const button = $("model-connect"), apiKey = $("model-api-key").value;
  button.disabled = true; $("model-load").disabled = true; $("model-save").disabled = true;
  $("model-message").textContent = "Validando a chave e carregando os catálogos…";
  try {
    const catalog = await request("/api/ai/openrouter/configure", {api_key: apiKey});
    await refreshSession();
    renderModelCatalog(catalog);
    $("model-message").textContent = "Chave validada. Ela fica na memória desta execução; agora escolha os modelos.";
  } catch (error) { $("model-message").textContent = error.message; }
  finally {
    $("model-api-key").value = ""; button.disabled = true;
    $("model-load").disabled = !sessionInfo?.api_key_configured;
  }
});
$("model-save").addEventListener("click", async () => {
  const button = $("model-save"); button.disabled = true;
  try {
    await request("/api/ai/models/select", {chat_model: $("model-chat").value, embedding_model: $("model-embedding").value});
    await refreshSession(); $("model-dialog").close(); status("Modelos atualizados.");
  } catch (error) { $("model-message").textContent = error.message; }
  finally { button.disabled = false; }
});

function selectedChatGPTAccount() {
  return chatgptInfo?.accounts?.find((account) => account.profile_id === $("chatgpt-account").value) || null;
}

function renderChatGPTModels(models, selectedModel) {
  const select = $("chatgpt-model");
  select.replaceChildren();
  for (const model of models) {
    if (!model || typeof model.id !== "string" || typeof model.name !== "string") continue;
    const option = node("option", model.name + " (" + model.id + ")");
    option.value = model.id;
    select.append(option);
  }
  if (!select.options.length) {
    const option = node("option", "Atualize o catálogo da conta conectada");
    option.value = "";
    select.append(option);
  }
  if (selectedModel && models.some((model) => model.id === selectedModel)) select.value = selectedModel;
  select.disabled = !selectedChatGPTAccount()?.plan_authorized || !models.length;
  $("chatgpt-model-use").disabled = select.disabled || !select.value;
  $("chatgpt-model-refresh").disabled = !selectedChatGPTAccount()?.plan_authorized;
  updateChatGPTTestState();
}

function updateChatGPTTestState() {
  const account = selectedChatGPTAccount();
  $("chatgpt-test").disabled = !account?.plan_authorized || !account.selected_model ||
    !$("chatgpt-test-consent").checked;
}

function updateProviderChoice() {
  const select = $("active-provider");
  const configured = new Set(sessionInfo?.ai_providers || []);
  const account = selectedChatGPTAccount();
  for (const option of select.options) {
    if (!option.value) continue;
    option.disabled = option.value === "chatgpt" ?
      !(configured.has("chatgpt") && account?.plan_authorized && account.selected_model) :
      !configured.has(option.value);
  }
  select.value = sessionInfo?.ai_provider || "";
}

async function refreshChatGPT() {
  try {
    chatgptInfo = await request("/api/chatgpt/status");
    const accounts = Array.isArray(chatgptInfo.accounts) ? chatgptInfo.accounts : [];
    const select = $("chatgpt-account");
    const activeId = chatgptInfo.active_profile_id;
    select.replaceChildren();
    const placeholder = node("option", accounts.length ? "Select a saved account" : "Nenhuma conta conectada");
    placeholder.value = "";
    select.append(placeholder);
    for (const account of accounts) {
      const label = account.email || account.name || "Conta ChatGPT";
      const suffix = account.plan_authorized ? " · plano autorizado" :
        account.connected ? " · precisa autorizar uso" : " · reconexão necessária";
      const option = node("option", label + suffix);
      option.value = account.profile_id;
      select.append(option);
    }
    if (activeId && accounts.some((account) => account.profile_id === activeId)) select.value = activeId;
    select.disabled = !accounts.length || !chatgptInfo.available;
    const account = selectedChatGPTAccount();
    if (!chatgptInfo.available) {
      $("chatgpt-status").textContent = chatgptInfo.error || "Armazenamento seguro indisponível. Instale o extra ChatGPT e reinicie o Studio.";
      $("chatgpt-identity").textContent = "";
      $("chatgpt-permission").textContent = "";
      $("chatgpt-expiry").textContent = "";
    } else if (!account) {
      $("chatgpt-status").textContent = "Nenhuma conta conectada.";
      $("chatgpt-identity").textContent = "";
      $("chatgpt-permission").textContent = "";
      $("chatgpt-expiry").textContent = "";
    } else {
      $("chatgpt-status").textContent = account.connected ? "Conta conectada" :
        account.status === "reauth_required" ? "Reauthentication required" : "Connection needs attention";
      $("chatgpt-identity").textContent = [account.name, account.email].filter(Boolean).join(" · ");
      $("chatgpt-permission").textContent = account.plan_authorized ? "ChatGPT plan usage: authorized" :
        account.connected ? "Signed in, but ChatGPT plan usage is not authorized. Reauthenticate and grant this permission to use inference." :
          "Sign in again to restore ChatGPT plan usage.";
      $("chatgpt-expiry").textContent = account.expires_at ?
        "Access token expires " + new Date(account.expires_at * 1000).toLocaleString() + ". Refresh is handled by the backend." : "";
      if (account.plan_authorized && account.plan_welcome_required && !$("chatgpt-welcome").open) {
        $("chatgpt-welcome").dataset.profileId = account.profile_id;
        $("chatgpt-welcome").showModal();
      }
    }
    $("chatgpt-connect").disabled = !chatgptInfo.available;
    $("chatgpt-add-account").disabled = !chatgptInfo.available;
    $("chatgpt-reauth").disabled = !chatgptInfo.available || !account;
    $("chatgpt-disconnect").disabled = !account?.connected;
    $("connection-status").textContent = $("chatgpt-status").textContent;
    $("connection-disconnect").hidden = !account?.connected;
    $("connect-paid").disabled = !chatgptInfo.available;
    if (sessionInfo?.ai_provider === "codex_legacy") { $("connection-status").textContent = "Conta Codex conectada."; $("connection-disconnect").hidden = false; }
    const models = Array.isArray(chatgptInfo.models) ? chatgptInfo.models : [];
    renderChatGPTModels(models, account?.selected_model);
    $("chatgpt-embedding-note").textContent = sessionInfo?.embedding_mode === "local" ?
      "Embeddings multilíngues locais; nenhuma conta adicional necessária." : sessionInfo?.embedding_mode === "vector" ?
      "Embeddings: " + (sessionInfo.embedding_model || "provider separado") + "." :
      "No embedding provider is configured. Retrieval uses lexical search; ChatGPT plan access does not include embeddings.";
    updateProviderChoice();
    if (chatgptInfo.available && account?.plan_authorized && !models.length) {
      $("chatgpt-model-refresh").disabled = true;
      try { await loadChatGPTModels({quiet: true}); }
      catch (_) { /* the user can refresh the catalog manually */ }
    }
  } catch (error) {
    $("chatgpt-status").textContent = error.message;
    $("chatgpt-connect").disabled = true;
    $("chatgpt-add-account").disabled = true;
  }
}

async function loadChatGPTModels({quiet = false} = {}) {
  if (!quiet) $("chatgpt-status").textContent = "Loading models available to this account…";
  $("chatgpt-model-refresh").disabled = true;
  try {
    const data = await request("/api/chatgpt/models/refresh", {});
    if (chatgptInfo) chatgptInfo.models = data.models;
    const account = selectedChatGPTAccount();
    renderChatGPTModels(data.models, account?.selected_model);
    if (!quiet) $("chatgpt-status").textContent = data.models.length + " models available for this account.";
  } finally {
    $("chatgpt-model-refresh").disabled = !selectedChatGPTAccount()?.plan_authorized;
  }
}

async function pollChatGPTAttempt(attemptId, generation) {
  const deadline = Date.now() + 300000;
  while (generation === chatgptPollGeneration && Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 1000));
    const attempt = await request("/api/chatgpt/attempt/" + encodeURIComponent(attemptId));
    if (!attempt || typeof attempt !== "object" || typeof attempt.status !== "string") continue;
    if (attempt.status === "connected") {
      $("chatgpt-open-auth").hidden = true;
      await refreshChatGPT();
      const connectedAccount = selectedChatGPTAccount();
      const firstModel = chatgptInfo?.models?.[0];
      if (connectedAccount?.plan_authorized && !connectedAccount.selected_model && firstModel?.id) {
        try { await request("/api/chatgpt/models/select", {model: firstModel.id}); await refreshChatGPT(); } catch (error) { $("chatgpt-status").textContent = error.message; }
      }
      await refreshSession();
      $("chatgpt-status").textContent = selectedChatGPTAccount()?.plan_authorized ?
        "Conta conectada e autorizada." :
        "A autorização de uso não foi concedida. Conecte novamente para usar a geração.";
      return;
    }
    if (["denied", "failed", "expired", "cancelled", "unknown"].includes(attempt.status)) {
      $("chatgpt-status").textContent = attempt.status === "denied" ?
        "Sign-in was cancelled or the requested permission was not granted." :
        "Sign-in did not complete. Try again or reauthenticate the selected account.";
      await refreshChatGPT();
      return;
    }
  }
  if (generation === chatgptPollGeneration) {
    $("chatgpt-status").textContent = "Sign-in is still pending. Return to this window after authorizing, or try again.";
  }
}

async function beginChatGPTSignIn({profileId = null, newAccount = false} = {}) {
  if (!chatgptInfo?.available) return;
  const authWindow = window.open("about:blank", "_blank");
  $("chatgpt-status").textContent = "Abrindo a página de autorização da OpenAI…";
  $("chatgpt-open-auth").hidden = true;
  try {
    const result = await request("/api/chatgpt/connect", {profile_id: profileId, new_account: newAccount});
    const target = new URL(result.authorization_url);
    if (target.origin !== "https://auth.openai.com") throw new Error("Unexpected authorization destination.");
    $("chatgpt-open-auth").href = target.href;
    $("chatgpt-open-auth").hidden = false;
    if (authWindow && !authWindow.closed) {
      authWindow.opener = null;
      authWindow.location.replace(target.href);
    }
    chatgptPollGeneration++;
    await pollChatGPTAttempt(result.attempt_id, chatgptPollGeneration);
  } catch (error) {
    if (authWindow && !authWindow.closed) authWindow.close();
    $("chatgpt-status").textContent = error.message;
  }
}

$("chatgpt-connect").addEventListener("click", () => {
  $("chatgpt-details").open = true;
  beginChatGPTSignIn({newAccount: true});
});
$("codex-legacy-connect").addEventListener("click", async () => {
  $("codex-legacy-details").open = true;
  const authWindow = window.open("about:blank", "_blank");
  if (!authWindow) {
    $("codex-legacy-message").textContent = "Permita janelas pop-up e tente novamente.";
    return;
  }
  try {
    const existing = await request("/api/codex-legacy/status", {});
    if (existing.connected) {
      authWindow.close();
      $("codex-legacy-message").textContent = "Conta já conectada. Preparando modelo…";
      const catalog = await request("/api/codex-legacy/models", {});
      if (!catalog.models?.length) throw new Error("Nenhum modelo disponível para esta conta. Tente novamente.");
      const previous = sessionInfo?.ai_provider === "codex_legacy" && catalog.models.find((model) => model.id === sessionInfo.ai_models?.[0]);
      await request("/api/codex-legacy/select", {model: previous?.id || catalog.models[0].id});
      await refreshSession();
      $("connection-disconnect").hidden = false;
      $("codex-legacy-message").textContent = "Conta conectada. Modelo pronto para uso.";
      return;
    }
    const result = await request("/api/codex-legacy/connect", {});
    const target = new URL(result.authorization_url);
    if (target.protocol !== "https:" || !["auth.openai.com", "chatgpt.com"].includes(target.hostname)) throw new Error("Destino de autenticação inesperado.");
    authWindow.opener = null;
    authWindow.location.replace(target.href);
    $("codex-legacy-message").textContent = "Aguardando a conclusão do login no navegador…";
    for (let attempt = 0; attempt < 150; attempt++) {
      await new Promise((resolve) => setTimeout(resolve, 2000));
      const state = await request("/api/codex-legacy/status", {});
      if (state.connected) {
        $("codex-legacy-message").textContent = "Conta conectada. Preparando modelo…";
        const catalog = await request("/api/codex-legacy/models", {});
        if (!catalog.models?.length) throw new Error("Nenhum modelo disponível para esta conta. Tente novamente.");
        await request("/api/codex-legacy/select", {model: catalog.models[0].id});
        await refreshSession();
        $("connection-disconnect").hidden = false;
        $("codex-legacy-message").textContent = "Conta conectada. Modelo pronto para uso.";
        return;
      }
      if (state.login_state === "failed" || state.login_state === "idle") {
        $("codex-legacy-message").textContent = "O login não foi concluído. Tente conectar novamente.";
        return;
      }
    }
    $("codex-legacy-message").textContent = "Login ainda pendente. Você pode verificar a conexão novamente.";
  } catch (error) {
    if (authWindow && !authWindow.closed) authWindow.close();
    $("codex-legacy-message").textContent = error.message;
  }
});
$("codex-legacy-models").addEventListener("click", async () => {
  try {
    const result = await request("/api/codex-legacy/models", {});
    const select = $("codex-legacy-model");
    select.replaceChildren();
    for (const model of result.models) {
      const option = node("option", model.name);
      option.value = model.id;
      select.append(option);
    }
    select.disabled = !result.models.length;
    $("codex-legacy-use").disabled = !result.models.length;
    $("codex-legacy-catalog").textContent = result.models.length ?
      "Selecione um modelo. O acesso será confirmado na primeira resposta." : "O Codex não retornou modelos no catálogo.";
  } catch (error) { $("codex-legacy-catalog").textContent = error.message; }
});
$("codex-legacy-use").addEventListener("click", async () => {
  try {
    await request("/api/codex-legacy/select", {model: $("codex-legacy-model").value});
    await refreshSession();
    $("codex-legacy-message").textContent = "Codex selecionado para geração.";
    $("model-dialog").close();
  } catch (error) { $("codex-legacy-message").textContent = error.message; }
});
$("codex-legacy-status").addEventListener("click", async () => {
  try {
    const state = await request("/api/codex-legacy/status", {});
    $("codex-legacy-message").textContent = state.connected ? "Conta conectada. Consulte o catálogo e selecione um modelo." : "Conta ainda não conectada (" + state.login_state + ").";
  } catch (error) { $("codex-legacy-message").textContent = error.message; }
});
$("codex-legacy-disconnect").addEventListener("click", async () => {
  try {
    await request("/api/codex-legacy/disconnect", {});
    await refreshSession();
    $("connection-disconnect").hidden = true;
    $("codex-legacy-message").textContent = "Sessão Codex desconectada localmente.";
  } catch (error) { $("codex-legacy-message").textContent = error.message; }
});
$("chatgpt-add-account").addEventListener("click", () => beginChatGPTSignIn({newAccount: true}));
$("chatgpt-reauth").addEventListener("click", () => {
  const account = selectedChatGPTAccount();
  if (account) beginChatGPTSignIn({profileId: account.profile_id});
});
$("chatgpt-account").addEventListener("change", async () => {
  try {
    const selected = await request("/api/chatgpt/accounts/select", {profile_id: $("chatgpt-account").value});
    chatgptInfo = {...chatgptInfo, ...selected};
    await refreshChatGPT();
    await refreshSession();
  } catch (error) { $("chatgpt-status").textContent = error.message; }
});
$("chatgpt-model-refresh").addEventListener("click", async () => {
  try { await loadChatGPTModels(); }
  catch (error) { $("chatgpt-status").textContent = error.message; }
});
$("chatgpt-model").addEventListener("change", () => {
  $("chatgpt-model-use").disabled = !$("chatgpt-model").value;
});
$("chatgpt-model-use").addEventListener("click", async () => {
  try {
    await request("/api/chatgpt/models/select", {model: $("chatgpt-model").value});
    await refreshChatGPT();
    await refreshSession();
    $("chatgpt-status").textContent = "ChatGPT is now the active generation provider.";
  } catch (error) { $("chatgpt-status").textContent = error.message; }
});
$("chatgpt-disconnect").addEventListener("click", async () => {
  const account = selectedChatGPTAccount();
  if (!account || !window.confirm("Disconnect " + (account.email || account.name || "this ChatGPT account") + "?")) return;
  try {
    const result = await request("/api/chatgpt/disconnect", {profile_id: account.profile_id});
    await refreshChatGPT();
    await refreshSession();
    $("chatgpt-status").textContent = result.revocation_confirmed ?
      "Disconnected. Local credentials were removed and remote revocation was confirmed." :
      "Disconnected locally. OpenAI could not confirm remote revocation; you can remove NEXUS in ChatGPT settings.";
  } catch (error) { $("chatgpt-status").textContent = error.message; }
});
$("chatgpt-test-consent").addEventListener("change", updateChatGPTTestState);
$("chatgpt-test").addEventListener("click", async () => {
  $("chatgpt-test").disabled = true;
  $("chatgpt-test-result").textContent = "Sending the one-time test request…";
  try {
    const result = await request("/api/chatgpt/test", {consent: $("chatgpt-test-consent").checked});
    $("chatgpt-test-result").textContent = result.usage ?
      "Response: " + result.response + " · " + result.usage.input_tokens + " input and " + result.usage.output_tokens + " output tokens" :
      "Response: " + result.response;
    await refreshSession();
  } catch (error) { $("chatgpt-test-result").textContent = error.message; }
  finally { updateChatGPTTestState(); }
});
$("active-provider-use").addEventListener("click", async () => {
  try {
    await request("/api/ai/provider/select", {provider: $("active-provider").value});
    await refreshSession();
    await refreshChatGPT();
  } catch (error) { $("chatgpt-status").textContent = error.message; }
});
$("chatgpt-welcome-ok").addEventListener("click", async () => {
  const profileId = $("chatgpt-welcome").dataset.profileId;
  $("chatgpt-welcome").close();
  if (!profileId) return;
  try {
    await request("/api/chatgpt/welcome", {profile_id: profileId});
    await refreshChatGPT();
  } catch (error) { $("chatgpt-status").textContent = error.message; }
});

new MutationObserver(() => { if (sessionInfo?.ai_provider !== "codex_legacy") $("connection-status").textContent = $("chatgpt-status").textContent; }).observe($("chatgpt-status"), {childList: true, characterData: true, subtree: true});
new MutationObserver(() => { $("connection-auth").hidden = $("chatgpt-open-auth").hidden; $("connection-auth").href = $("chatgpt-open-auth").href; }).observe($("chatgpt-open-auth"), {attributes: true, attributeFilter: ["hidden", "href"]});
new MutationObserver(() => { $("connection-status").textContent = $("codex-legacy-message").textContent; }).observe($("codex-legacy-message"), {childList: true, characterData: true, subtree: true});
async function initialize() {
  showWelcomeFrog();
  try {
    let session;
    try { session = await request("/api/session"); }
    catch (error) {
      if (projectId === "local") throw error;
      projectId = "local"; sessionStorage.setItem("nexus-project", projectId);
      session = await request("/api/session");
    }
    state.token = session.token;
    await refreshProjects();
    await refreshSession();
    await refreshList();
    await refreshSuggestions();
    if (window.location.pathname === "/fontes") await showSources({updatePath: false});
    else if (window.location.pathname === "/mapa") await showAtlas({updatePath: false});
  } catch (error) { $("provider-notice").hidden = false; $("provider-notice").textContent = "Não foi possível conectar ao servidor local."; status(error.message, true); }
}
initialize();
