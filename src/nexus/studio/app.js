"use strict";
let token = "", corpusFingerprint = "";
const $ = (id) => document.getElementById(id);
const message = (text, error = false) => { $("message").textContent = text; $("message").className = error ? "error" : ""; };
async function api(path, body) {
  const response = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json", "X-Nexus-Token": token}, body: JSON.stringify(body)});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Falha na solicitação.");
  return data;
}
function element(tag, text, className) { const item = document.createElement(tag); item.textContent = text; if (className) item.className = className; return item; }
function renderDocuments(docs) {
  $("doc-count").textContent = String(docs.length).padStart(2, "0");
  const list = $("documents"); list.replaceChildren();
  if (!docs.length) list.append(element("li", "Nenhuma fonte carregada.", "empty"));
  for (const doc of docs) {
    const li = document.createElement("li"); const name = element("span", doc.name); name.title = doc.revision_id;
    const remove = element("button", "Excluir", "lab-remove"); remove.type = "button"; remove.setAttribute("aria-label", `Excluir ${doc.name}`);
    remove.addEventListener("click", async () => {
      if (!window.confirm(`Excluir “${doc.name}” das fontes? Respostas anteriores relacionadas às fontes ficarão indisponíveis.`)) return;
      remove.disabled = true;
      try { await api("/api/documents/remove", {revision_id: doc.revision_id, corpus_fingerprint: corpusFingerprint}); await refresh(); clearResults(); message(`“${doc.name}” foi removido das fontes.`); }
      catch (error) { message(error.message, true); try { await refresh(); } catch (_) {} }
      finally { remove.disabled = false; }
    });
    li.append(name, element("b", String(doc.chunks)), remove); list.append(li);
  }
}
function clearResults() { $("results").replaceChildren(element("div", "Fontes alteradas. Execute uma nova consulta.", "empty-state")); $("candidates").replaceChildren(element("div", "Fontes alteradas. Analise-as novamente.", "empty-state")); $("result-count").textContent = ""; $("latency").textContent = "AGUARDANDO CONSULTA"; }
async function refresh() { const response = await fetch("/api/session"); if (!response.ok) throw new Error("Não foi possível iniciar a sessão."); const data = await response.json(); token = data.token; corpusFingerprint = data.corpus_fingerprint; renderDocuments(data.documents); for (const option of $("strategy").options) if (["dense", "hybrid"].includes(option.value)) option.disabled = !data.ai_enabled; $("ai-answer").disabled = !data.ai_enabled; $("ai-state").textContent = data.ai_provider === "openrouter" ? (data.ai_enabled ? "OPENROUTER · EXTERNO" : "OPENROUTER · SELECIONE MODELOS") : data.ai_enabled ? "OLLAMA CONFIGURADO" : "IA NÃO CONFIGURADA"; $("ai-disclosure").textContent = data.ai_provider === "openrouter" ? "Consultas e documentos serão enviados ao OpenRouter e podem gerar custos. Citações não comprovam suporte semântico." : "Dados e consulta são enviados ao provider configurado. Citações não comprovam suporte semântico."; $("provider-settings").hidden = data.ai_provider !== "openrouter"; $("provider-models").textContent = data.ai_models ? `Chat: ${data.ai_models[0]} · Embeddings: ${data.ai_models[1]}` : "Nenhum par de modelos selecionado."; }
$("load-models").addEventListener("click", async () => {
  try {
    message("Carregando catálogos externos do OpenRouter.");
    const data = await api("/api/ai/models", {});
    for (const [id, models] of [["chat-model", data.chat_models], ["embedding-model", data.embedding_models]]) {
      const select = $(id); select.replaceChildren();
      for (const model of models) { const option = element("option", `${model.name} (${model.id})`); option.value = model.id; select.append(option); }
    }
    $("select-models").disabled = !data.chat_models.length || !data.embedding_models.length;
    message("Catálogos carregados; selecione os modelos para ativar as buscas de IA.");
  } catch (error) { message(error.message, true); }
});
$("select-models").addEventListener("click", async () => {
  try {
    await api("/api/ai/models/select", {chat_model: $("chat-model").value, embedding_model: $("embedding-model").value});
    await refresh(); clearResults(); message("Modelos configurados; o índice será reconstruído na próxima consulta de IA.");
  } catch (error) { message(error.message, true); }
});
$("demo").addEventListener("click", async () => { try { await api("/api/demo", {}); await refresh(); clearResults(); message("Corpus sintético Axiom carregado e indexado."); } catch (error) { message(error.message, true); } });
$("files").addEventListener("change", async (event) => {
  let added = 0;
  for (const file of event.target.files) {
    try {
      const text = await window.NexusFiles.extract(file, api);
      await api("/api/documents", {name: file.name, text}); added++;
    } catch (error) { message(`${file.name}: ${error.message}`, true); break; }
  }
  await refresh(); if (added) { clearResults(); if (added === event.target.files.length) message(`${added} documento(s) importado(s) e indexado(s).`); }
  event.target.value = "";
});
async function runSearch(answer = false) {
  try {
    let chosen = $("strategy").value;
    if (answer && !["dense", "hybrid"].includes(chosen)) chosen = "hybrid";
    if (["dense", "hybrid"].includes(chosen)) {
      message("Consultando modelos; a primeira consulta também constrói o índice de embeddings.");
      const data = await api(answer ? "/api/ai/answer" : "/api/ai/search", {query: $("query").value, limit: 5, strategy: chosen});
      const container = $("results"); container.replaceChildren();
      $("result-count").textContent = ` / ${data.results.length}`;
      $("latency").textContent = `${data.latency_ms} MS · MEDIDO`;
      if (data.answer) {
        container.append(element("h3", "Resposta gerada · confira as fontes"));
        for (const claim of data.answer.claims) {
          const card = element("article", "", "result");
          card.append(element("p", claim.text), element("p", `Evidências: ${claim.evidence.map(item => item.evidence_id).join(", ")}`, "meta"));
          container.append(card);
        }
        for (const gap of data.answer.gaps) container.append(element("p", `Lacuna: ${gap}`, "muted"));
      }
      if (!data.results.length) container.append(element("div", "Nenhuma evidência recuperada.", "empty-state"));
      for (const item of data.results) {
        const card = element("article", "", "result");
        card.append(element("h3", item.document), element("blockquote", item.text),
                    element("p", `Score ${item.score.toFixed(6)} · evidência ${item.span.evidence_id} · caracteres [${item.span.start}, ${item.span.end})`, "meta"));
        container.append(card);
      }
      message("Resultado experimental; similaridade e citações não comprovam que a resposta seja sustentada pelas fontes.");
      return;
    }
    const compare = $("strategy").value === "compare";
    const payload = {query: $("query").value, limit: 5, strategy: $("strategy").value};
    const response = await api(compare ? "/api/compare" : "/api/search", payload);
    const searches = compare ? response.searches : [response];
    const container = $("results"); container.replaceChildren();
    $("result-count").textContent = compare ? " / COMPARAÇÃO" : ` / ${searches[0].results.length}`;
    $("latency").textContent = compare ? "TEMPOS POR BUSCA" : `${searches[0].latency_ms} MS · MEDIDO`;
    for (const data of searches) {
    if (compare) container.append(element("h3", `${data.strategy === "bm25" ? "BM25 lexical" : "Sobreposição de termos"} · ${data.results.length} trechos · ${data.latency_ms} ms medidos`));
    if (!data.results.length) container.append(element("div", "Nenhum trecho corresponde aos termos. Isso não prova que a informação não exista.", "empty-state"));
    for (const [index, result] of data.results.entries()) {
      const card = element("article", "", "result"); const head = element("div", "", "result-head");
      head.append(element("span", `EVIDENCE / ${String(index + 1).padStart(2, "0")}`, "eyebrow"), element("span", `SCORE ${result.score}`, "tag"));
      const title = element("h3", result.document); const quote = element("blockquote", result.text);
      const meta = element("p", `Caracteres [${result.span.start}, ${result.span.end}) · termos: ${result.matched_terms.join(", ")}`, "meta");
      const details = element("details", "", "details"); details.append(element("summary", "Referências e integridade"), element("p", `Revisão: ${result.span.document_revision_id}`), element("p", `Evidência: ${result.span.evidence_id}`), element("p", `SHA-256 do trecho: ${result.span.quote_sha256}`));
      card.append(head, title, quote, meta, details); container.append(card);
    }
    }
    message((compare ? "Comparação exploratória de uma execução por estratégia; não é benchmark nem mede qualidade. " : "") + searches[0].limitations.join(" "));
  } catch (error) { message(error.message, true); }
}
$("search-form").addEventListener("submit", (event) => { event.preventDefault(); runSearch(); });
$("ai-answer").addEventListener("click", () => runSearch(true));
$("extract").addEventListener("click", async () => {
  try {
    const data = await api("/api/candidates", {});
    const container = $("candidates"); container.replaceChildren();
    if (!data.candidates.length) container.append(element("div", "Nenhum candidato encontrado com os padrões disponíveis; isso não prova ausência de requisitos.", "empty-state"));
    for (const item of data.candidates) {
      const card = element("article", "", "result");
      const head = element("div", "", "result-head");
      head.append(element("span", "REQUIRES / CANDIDATO", "eyebrow"), element("span", item.document, "tag"));
      const title = element("h3", `${item.action} → ${item.prerequisite}`);
      const details = element("details", "", "details");
      details.append(element("summary", "Referências e integridade"), element("p", `Revisão: ${item.span.document_revision_id}`), element("p", `Evidência: ${item.span.evidence_id}`), element("p", `SHA-256 do trecho: ${item.span.quote_sha256}`));
      card.append(head, title, element("blockquote", item.text), element("p", `Caracteres [${item.span.start}, ${item.span.end}) · extração textual não validada`, "meta"), details);
      container.append(card);
    }
    message(`${data.sentences_examined} sentenças examinadas. ${data.truncated ? "Limite atingido; resultado parcial. " : ""}${data.limitations.join(" ")}`);
  } catch (error) { message(error.message, true); }
});
refresh().catch((error) => message(error.message, true));
