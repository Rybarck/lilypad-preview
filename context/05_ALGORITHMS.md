# 05 — Algoritmos e hipóteses de pesquisa

Os nomes abaixo são provisórios. A contribuição científica não foi verificada. Priorizar implementações simples, medir baselines e só depois otimizar.

## A. Organizational Graph Discovery (OGD)
Extrair candidatos tipados por chunk, validar spans, canonicalizar nomes e resolver aliases dentro do tenant. Blocking por tipo/identificador reduz comparações quadráticas. Combinar alias exato, contexto e similaridade para candidatos ambíguos, com limiar conservador e revisão. Validar relações e anexar proveniência. Medir precision/recall de entidades/arestas e merges incorretos.

## B. Hierarchical Knowledge Routing (HKR)
Ver `02_KNOWLEDGE_ATLAS.md`. Começar por comunidades explícitas; explorar Leiden/HDBSCAN posteriormente. Comparar recuperação global, rota única, top-n rotas e fallback. Evitar corte rígido por departamento. Medir perda de evidência cross-department, tamanho do conjunto candidato e latência.

## C. Process Reconstruction (PR)
Extrair passos e relações em documentos independentes, agrupar candidatos de mesmo processo, reconciliar aliases, preservar precondições, alternativas e evidências contraditórias. Validar grafo tipado. Aresta de precedência só com evidência; dependência sem ordem explícita não produz sequência total. Detectar ciclos, mas não excluir loops de processo legítimos. Medir F1 de passos e relações, ordem parcial, condições, proveniência e lacunas.

## D. Process-Aware Retrieval (PAR)
Hipótese central: recuperação orientada à cobertura de obrigações, além de similaridade, melhora respostas procedurais sob orçamento comparável.

### Pontuação candidata
`score(d) = α S(d) + β P(d) + γ G(d) + δ V(d) − λ C(d)`

- S: relevância textual/vetorial (ou RRF de rankings).
- P: relevância para processo e obrigações descobertas.
- G: proximidade por relações tipadas úteis.
- V: validade temporal e autoridade conforme regras do domínio.
- C: custo e redundância.

Normalizar features e calibrar pesos em conjunto de desenvolvimento, nunca no teste final. Autorização é filtro obrigatório, não feature. Não presumir que documento recente é válido: distinguir `effective_at` de `ingested_at` e aplicar autoridade definida.

### Seleção de evidências por cobertura
Proposta: maximizar cobertura ponderada de obrigações identificadas + relevância − redundância, sujeito ao orçamento de tokens. A função de cobertura pode contar cada obrigação apenas uma vez, evitando selecionar várias cópias de uma mesma regra. Greedy inicial escolhe maior ganho marginal por token. Respeitar evidências complementares; não prometer garantia de aproximação quando a função não tiver propriedades necessárias, como monotonicidade/submodularidade. Comparar com top-k, MMR e recuperação por grafo sem cobertura.

### Pseudocódigo
```text
PAR(request):
    access = authorize(request.principal)
    snapshot = resolve_snapshot(request)
    budget = request.budget
    seeds = hybrid_search(request.query, access, snapshot, budget)
    routes = atlas.route(seeds, access, budget)
    processes = discover_candidates(seeds, routes, access)
    obligations = derive_obligations(request.query, processes, seeds)
    evidence_pool = authorized_evidence(seeds)
    repeat at most budget.max_iterations:
        expanded = expand_typed_edges(processes, routes, access, budget)
        evidence_pool += evidence_for(expanded, access)
        obligations = refine_obligations(obligations, expanded, evidence_pool)
        selected = select_under_token_budget(evidence_pool, obligations)
        gaps, conflicts = assess_coverage(selected, obligations)
        if sufficient(gaps, conflicts) or exhausted(budget) or stalled(): break
        candidates = targeted_search(gaps, access, budget)
        evidence_pool += candidates
        routes, processes = update_candidates(routes, processes, candidates)
    return bundle(selected, obligations, gaps, conflicts, trace, snapshot)
```
Inicializar `selected/gaps/conflicts` mesmo quando orçamento impedir o loop. Deduplicar IDs, evitar visitar nós repetidamente e registrar contadores. Todas as funções respeitam ACL e orçamento acumulado. Se não há processo candidato, retornar recuperação híbrida e status apropriado.

### Critérios de parada
Suficiência observada, ausência de ganho marginal, pool esgotado, timeout, limites de hops, candidatos, iterações ou tokens. O trace deve distinguir motivo de parada e obrigações não resolvidas. Não repetir a mesma consulta sem justificativa.

## Ablações obrigatórias
PAR completo vs. sem Atlas; sem expansão; sem cobertura; sem vigência/autoridade (em corpus sintético seguro); sem busca por lacunas. Manter modelo, embeddings, corpus, limite de tokens e configurações comparáveis; medir custo adicional das etapas. Incluir erros e categorias nas quais baseline vence. Ver `06_ENTERPRISE_BENCH.md`.
