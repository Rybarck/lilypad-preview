# Arquitetura de referência — NEXUS

Status: arquitetura de referência, com implementação parcial. Leia `AGENTS.md`, `context/` e os ADRs antes de modificar contratos. Além dos contratos e parser, existe um laboratório local efêmero com busca lexical; não há pipeline procedural, autenticação ou recuperação autorizada. [Pesquisa](RESEARCH.md) e [plano de benchmark e integração](BENCHMARK.md) complementam este documento.

O laboratório possui buscas lexicais por sobreposição e BM25 e um extrator determinístico de padrões simples `REQUIRES`, sempre candidato, com span original e limites. Esse extrator opera exclusivamente sobre texto já disponibilizado pelo chamador; não prova suporte semântico ou autorização, não cria um grafo nem implementa ProcessRAG. O avaliador offline de evidências recebe predições e gold separados e não é runner ou isolamento de segurança. Detalhes e tradeoffs no ADR 007.

## Objetivo e fronteiras

O SDK Python transforma fontes autorizadas em um Atlas consultável e um pacote de evidências procedurais, com trilha e lacunas. O núcleo funciona sem frontend, LangChain ou LangGraph. Somente leitura no MVP: não executar operações de negócio. O SDK local é uma biblioteca dentro do processo do cliente: não é fronteira de segurança contra um chamador malicioso com acesso direto à memória/arquivos. Autenticação, proteção dos artefatos e autorização confiável são responsabilidades do hospedeiro e de adaptadores seguros; ausência de integração é bloqueio de uso com dados sensíveis, não uma permissão implícita.

```mermaid
flowchart LR
  subgraph Build[Construção: contexto administrativo autorizado]
    D[Fontes versionadas e ACL] --> I[Parser e spans]
    I --> X[Extração de candidatos]
    X --> R[Resolução conservadora]
    R --> G[Atlas: grafo e comunidades]
    I --> T[Índice textual]
    I --> V[Índice vetorial opcional]
    G --> S[Snapshot consistente]
    T --> S
    V --> S
  end
  subgraph Read[Consulta: principal autenticado e orçamento]
    Q[Consulta + contexto confiável] --> A[Política atual e sessão autorizada]
    A --> H[Busca inicial filtrada]
    S --> H
    H --> K[Rotas e expansão autorizadas]
    K --> P[ProcessRAG: obrigações, evidências e lacunas]
    P --> C[Revalidar autorização atual]
    C --> B[EvidenceBundle + trace seguro]
    B --> L[Integrações opcionais]
  end
```

Construção e consulta não compartilham permissões de forma implícita. O snapshot fixa versões e configuração de dados, não congela autorização: a política atual prevalece inclusive em consultas históricas. Uma consulta com `as_of` aplica validade da fonte naquele instante, mas usa acesso atual. Adaptação para um serviço exige fronteira externa autenticada, proteção dos índices e isolamento das operações.

## Contratos e semântica

`src/nexus/core` contém tipos e interfaces iniciais versionadas em Python. Os ADRs e este documento complementam os tipos; campos descritos como futuros ainda não são implementados. A chave de tenant é obrigatória, obtida do contexto autenticado do host. IDs de revisão e hash de conteúdo identificam a fonte; ID lógico permanece distinto de revisão. Todo texto/citação é dado não confiável. Revisões podem possuir períodos de vigência e autoridade; tempo de ingestão não é vigência. Data/hora deve ser timezone-aware, normalizada para UTC na persistência.

**Spans:** representados como índices de caracteres Unicode em texto decodificado UTF-8, intervalo `[start, end)`, contados sobre a revisão textual exata, sem normalização adicional após a criação dos offsets. Guardar digest e revision ID; conferir limites e digest/citação contra texto no ingresso e na materialização. Nomes de arquivos, offsets em bytes, quebras de linha convertidas e texto normalizado não são substitutos do conteúdo versionado. Caso o parser transforme texto, a referência é ao texto extraído versionado e a origem bruta deve permanecer rastreável.

**Alegações e relações:** estados candidato/validado/rejeitado/superado/em conflito são distintos de origem explícita/inferida/observada/validada por humano. Uma citação localizável não prova que o texto sustenta a alegação: verificar suporte é etapa separada, sem alegar solução automática completa. `REQUIRES` aponta ação → pré-requisito; `PRECEDES` aponta anterior → posterior. Dependência não gera ordem total nem aresta de precedência automaticamente. Uma fonte que diz A e B pode representar ambos como requisitos sem ordenar A versus B. Guardas e alternativas são dados declarativos, nunca código executado. Relações são candidatas até validarem suporte e escopo. Ciclos são detectados, mas não eliminados: loop sustentado e inconsistência são estados diferentes; se não classificados, reportar ambiguidade.

**Suporte:** um artefato derivado pode ter alternativas de suporte: OR de grupos; dentro de cada grupo, AND dos spans. Sem reconstrução por alternativa autorizada, interseção global é conservadora, porém pode limitar acesso legítimo. Nunca fazer união de ACL. Uma derivação, comunidade ou resumo sem suporte/ACL verificável é inacessível. ID canônico ou alias comum não autoriza fusão entre tenants. Os contratos atuais ainda não implementam a rederivação autorizada.

**Obrigações e saída:** estados `unknown`, `supported`, `conflicting`, `not_applicable` requerem razões/evidência quando cabível. `sufficient` cobre apenas obrigações identificadas para a pergunta; não prova completude global. Lacuna conhecida e ausência de processo têm semânticas distintas; não inventar um requisito que não existe no corpus. Conflitos sem regra de autoridade/vigência explícita não são resolvidos pelo score. `partial` informa orçamento, estagnação, conflito ou lacuna; `not_found` não significa inexistência. Não mostrar IDs, contagens, arestas ou mensagens que revelem documentos inacessíveis.

## Segurança e ciclo de vida

Uma sessão de leitura é criada por mecanismo confiável a partir de identidade autenticada; um objeto fornecido pelo usuário não é prova de identidade. Cada índice, operação de grafo, materialização e síntese recebe a mesma sessão imutável. ACL e tenant são filtros **antes** de ranking/top-k, antes de cada salto e antes da saída. Índices que não garantem esse contrato não podem ser usados para dados protegidos. IDs, comunidade, ranking, trace, agregações e erros também devem respeitar a visão autorizada. A resposta de negação é genérica. Cache depende de tenant, escopo efetivo, versão da política, snapshot e configuração, sem reutilização entre privilégios diferentes.

Revalide política atual antes de materializar a resposta; revogação durante consulta invalida resultados, cache e artefatos dependentes, de forma fail-closed. Para evitar TOCTOU efetivamente, o host precisa de mecanismo transacional ou epoch/lease de autorização com verificação atômica no momento da publicação; apenas conferir uma versão no início e fim não prova ausência de corrida. Se não houver garantia, rejeitar ou reiniciar. Controle de tempos/side channels ainda é risco a medir, não garantia comprovada. Exclusão/revogação de fonte invalida materializações derivadas; snapshot antigo nunca contorna revogação.

## Workflows de busca (especificação, ainda não implementados)

Um orçamento cumulativo único cobre candidatos, visitas, hops, fanout, iterações, tokens, deadline monotônico e, quando houver, chamadas externas. Consumo deve ser reservado antes de qualquer operação e compartilhado entre fallback e pesquisa de lacunas; interrupções deixam estado parcial inicializado. Deadline não deve ser recomeçado em cada fase. No output, trace público contém apenas contadores e decisões da visão autorizada; auditoria privilegiada é separada e deve obedecer à política.

```mermaid
flowchart TD
  A[Autenticar no host, criar sessão e deadline] --> B[Resolver snapshot; política atual]
  B --> C[Busca lexical e opcional vetorial com filtro antes de top-k]
  C --> D[Seeds e candidatos a processo]
  D --> E[HKR: top-n comunidades autorizadas + relações transversais]
  E --> F[PAR: expandir arestas tipadas e derivar obrigações]
  F --> G[Selecionar evidências por ganho marginal e orçamento]
  G --> H{Suficiente, esgotou ou estagnou?}
  H -- não --> I[Buscar lacunas conhecidas com orçamento restante]
  I --> F
  H -- sim --> J[Revalidar autorização e construir bundle parcial ou suficiente]
  J --> O[Resposta opcional fundamentada; sem executar ações]
```

### HKR — roteamento hierárquico

1. A partir de seeds autorizadas, ranquear múltiplas comunidades disponíveis na visão do principal por correspondência lexical/entidades e força das evidências. Metadado explícito de departamento não é equivalente a comunidade inferida.
2. Abrir até `n` rotas com orçamento partilhado; atravessar relações relevantes interdepartamentais apenas se fonte, aresta e destino forem autorizados. Nunca montar comunidade global com informação secreta e filtrá-la depois.
3. Se rotas forem fracas ou faltarem evidências conhecidas, executar busca global autorizada e limitada com restante do mesmo orçamento. Deduplicar nós e registrar causa e consumo seguro. Sem seed/rota, fallback textual é válido; não fabricar processo.
4. Comparar global, rota única, múltiplas rotas e fallback em recall, custo e falhas. Pontuações e `n` são hiperparâmetros calibrados somente em desenvolvimento; não são desempenho medido.

### PAR — recuperação orientada a processos

```text
PAR(request, verified_session):
  assert session_was_issued_by_trusted_host_and_not_expired()
  state = empty_bundle_and_safe_trace(); budget = shared_budget_with_deadline(request)
  snapshot = resolve_consistent_snapshot(request.snapshot, current_policy)
  seeds = authorized_search_before_topk(request.query, snapshot, session, budget)
  candidates, routes = discover_and_route(seeds, session, budget)
  obligations = derive_obligations_from_query_and_authorized_evidence(seeds, candidates)
  pool = evidence_from_authorized_seeds(seeds)
  selected, gaps, conflicts = evaluate(pool, obligations, budget)  # também se iterações = 0
  while budget.permits_iteration() and not stalled and not locally_sufficient:
    nodes = expand_authorized_typed_edges(candidates, routes, session, budget)
    pool += authorized_evidence(nodes, session, budget)
    obligations = refine_without_gold_or_inventing_requirements(obligations, nodes, pool)
    selected = greedy_gain_per_token(pool, obligations, budget)
    gaps, conflicts = evaluate_support_validity_and_conflicts(selected, obligations)
    if not locally_sufficient and budget.remaining():
      pool += targeted_authorized_search(known_gaps, session, budget)
    stalled = no_new_authorized_evidence_or_obligation()
  atomically_revalidate_policy_or_fail_closed(session)
  return materialize_safe_bundle(selected, gaps, conflicts, stop_reason, snapshot)
```

Antes do score aplicar filtros rígidos de tenant, ACL e política temporal; conflito de autoridade não é decidível só por ranking. RRF lexical/vetorial é baseline quando vetores existem; score pode combinar relevância, relação procedural e custo normalizados, com pesos calibrados em dev. Seleção gulosa pode escolher maior ganho marginal de cobertura por token, deduplicando suporte, mas grupos que exigem evidências conjuntas violam pressupostos simplificadores: não prometer aproximação ótima nem descartar combinações complementares. Validar conflitos, credibilidade e vigência separadamente; `sufficient` é política local, não verdade global. Se não há processo, recuperar evidência genérica e status correspondente; não supor que pipeline funcione antes da implementação.

## Estrutura e gates

`core/` e contratos pertencem ao integrador; o parser e um laboratório lexical já existem, enquanto `extraction/`, `atlas/`, `processrag/`, `security/` e avaliação dependem dos contratos acordados. Dependências opcionais devem ficar fora do core; testar e piná-las ao introduzir, sem fabricar lockfile. NetworkX/SQLite são candidatas locais, não dependências instaladas nem decisões de escala. A integração LangChain/LangGraph é adaptador posterior. Limites: sem retrieval autorizado, fornecedor de extração, política efetiva, benchmark executado, garantias de produção, licença escolhida ou avaliação completa de originalidade. Próximo passo: integrador revisa contratos e entrega G0/G1 definidos em `BENCHMARK.md`.

## Lacunas atuais dos tipos

Os value objects verificam somente invariantes locais e presença das referências de evidência no bundle, sem comprovar autenticidade de sessão, isolamento de tenant, semântica de suporte, integridade do conteúdo na origem ou consistência do snapshot. `branch_id`/`condition_id` não implementam conectivos AND/OR de processos; estes devem ser especificados antes de congelar o contrato. Documentos/revisões, validade, autoridade, versão de snapshot, resolução de entidades, serialização e medição de orçamento também permanecem a definir/implementar. AND/OR dos grupos de suporte de evidências já tem representação estrutural; isso não valida a autorização ou a evidência. `AuthorizedPublisher` é somente uma porta: nenhum código coordena publicação e revogação atualmente.
