# Tarefas e dependências

Avanço de 02/12/2026: busca e expansão internas aceitam orçamento compartilhado e verificações cooperativas de prazo, com limites descritos no ADR 028. Parsing/construção não são interrompíveis e a integração segura com publicação continua pendente.


Atualização de 01/12/2026: há teste HTTP sintético com ChatGPT real e LangGraph; 278 testes de unidade/integração passaram com uma exclusão esperada. Candidatas condicionais e conflitos literais, aliases revisados internos, lote atômico interno e melhorias gráficas foram adicionados. Os gates de autorização de produção, revisão autenticada, semântica procedural abrangente, benchmark independente e escala continuam abertos; ver DEVELOPMENT_STATUS.md e ADRs 023–027.


Trace procedural: as buscas BM25 e lexical de sementes agora são registradas após a conclusão da ferramenta, com contagens reais; progresso interno ao vivo, identificação de fontes nessas etapas e testes completos com LangGraph permanecem pendentes.


Avanço de 01/12/2026: o adaptador de requisitos do agente consome o resultado procedural local, aceita sementes verificadas e propaga lacunas. O teste de ponta a ponta com LangGraph/modelo real, o detalhamento de buscas no trace e os gates de segurança e ProcessRAG continuam pendentes. Ver DEVELOPMENT_STATUS.md.


Andamento conversacional: interface de chat e histórico local, StateGraph, streaming direto, anexos efêmeros, checkpoints, resumos limitados e ramificação existem como experimento (ADR 016). Permanecem em aberto autorização real/revogação, isolamento, ferramentas de Atlas/ProcessRAG, modelo real e avaliação. Não apresentar o protótipo como conclusão desses gates.

Avanço: adaptador OpenRouter e catálogos no Studio (ADR 015); validação real, contabilidade de custos, autorização e isolamento continuam pendentes.

Atualização: experimento isolado de embeddings Ollama, extração estruturada e síntese com citações foi iniciado (ADR 014). Pendente validar modelo real e medir qualidade; não altera os gates de autorização nem completa ProcessRAG, Atlas, LangGraph ou benchmark.

Atualização mais recente: busca lexical interna pré-filtrada por tenant e grants histórico/atual foi prototipada na autoridade em memória (ADR 013). Ainda faltam orçamento cooperativo, expansão autorizada e publicação coordenada; a tarefa 4 permanece parcial e não libera integração com clientes.

Atualização de 26/11/2026: busca local limitada por vizinhança de candidatos e comparação exploratória lexical no Studio estão disponíveis somente para corpus pré-autorizado. Parser possui teto configurável de chunks. Esses incrementos não concluem os gates de autorização, Atlas, ProcessRAG, integração vertical ou benchmark; mantenha a ordem abaixo.

| Ordem | Tarefa | Owner | Dependências / aceite |
|---|---|---|---|
| 1 | Contratos de documento, revisão, ACL e snapshots | Integrador/core | IDs, hash, vigência e tenant validados; testes; nenhuma simulação de autenticação |
| 2 | Orçamento cumulativo | Core | Limites e deadline monotônico; testes de exaustão e estado |
| 3 | Contratos de condições, ramificações e suporte de steps | Integrador/core | Semântica AND/OR explícita, evidências e versionamento; revisão QA |
| 4 | Autorização e armazenamento local | Security/core | Filtrar antes de top-k e a cada salto; revogação e tenant; testes adversariais |
| 5 | Ingestão e extração | Ingestion | G0 revisado; spans Unicode e provider de extração; sem fake de produção |
| 6 | Atlas e ProcessRAG | Atlas / ProcessRAG | G0 e entradas integráveis; expansão autorizada, orçamento e evidências |
| 7 | Vertical slice | Integrador / QA | Fluxo real reproduzível, ausência/conflicto/ACL e documentação |
| 8 | Baselines e EnterpriseBench | Benchmark | Gold isolado; métricas e execução reproduzível após slice |

O integrador é o único responsável por congelar ou mudar contratos compartilhados. `docs/BENCHMARK.md` contém ownership, gates e protocolo completos. LangChain/LangGraph e Studio dependem do motor funcional.


Atualização: o contrato inicial de revisão e o parser puro foram implementados; ACL, snapshots e integração segura permanecem pendentes. As tarefas 1 e 5 continuam parciais.

O laboratório local inicial antecede o Studio completo: importar texto, carregar demo, buscar lexicalmente e inspecionar spans. Próximas etapas seguem os gates acima: autorização e snapshots antes de dados protegidos; pipeline procedural antes de exploradores de grafo/processo; estratégias e runner antes de comparação, ablações e exportação de benchmark; configuração de providers e segredos no backend.

Avanço parcial: extrator de padrões de requisitos candidatos com evidência, BM25 local e avaliador offline de IDs; nenhum substitui os gates 3–8. Prioridade seguinte: contratos de condições e snapshots, política/sessão confiável e publicação coordenada com revogação, depois grafo e retrieval limitado; integrar LangChain/LangGraph somente a uma porta de retrieval autorizada.

Avanço posterior: snapshot textual limitado e política de grants em memória implementados isoladamente; não há armazenamento de leitura autorizada nem publicação coordenada. Próximo gate: integrar um store que filtre antes de qualquer ranking/estatística e no materializar spans, namespacear evidências por tenant e snapshot e implementar publicação/revogação atomicamente no host, com testes adversariais. Depois habilitar expansão de grafo sob o mesmo contrato.

Avanço: leitor interno de spans consulta sessão e grant no snapshot e verifica integridade; ainda não é store seguro para publicação ou leitura histórica. Próximo passo: autoridade atual por tenant/documento para reclassificação e exclusão, índice filtrado antes de estatísticas/top-k e publicação transacional coordenada com a mesma autoridade de revogação. Testar corridas, ausência de ACL e vazamentos indiretos antes de integrar Studio ou grafo.

Avanço: registro de classificação atual em memória integrado ao leitor interno, que requer grants para escopos histórico e atual e detecta alterações no registro durante leitura. Próximo gate: autoridade transacional única para grants, classificação e commit de divulgação, seguida por índice filtrado antes de estatísticas/top-k. O registro em memória não fornece durabilidade, autenticação ou coordenação multiprocesso.

Avanço posterior: protótipo de autoridade unificada serializa política, classificação e commit de um span em outbox interna. Falta implementação de divulgação real coordenada com revogação, autenticação/destinatário, falhas e suportes múltiplos; a outbox não é divulgação. Em paralelo com essa fundação, definir condições/ramificações; depois implementar índice filtrado, grafo com expansão autorizada e ProcessRAG sobre evidências.

Construção inicial do Atlas iniciada: builder interno de grafo candidato a partir de snapshot real e schemas isolados de condições/branches. Próximos gates: autorização por fonte/nó/aresta/suporte antes de ranking, fanout e trace, orçamento cumulativo e publicação coordenada; depois travessia, reconstrução procedural, conflitos/lacunas e avaliação. O builder atual não é uma visão autorizada.

Etapa de robustez: extração conservadora de segmentos com ponto e vírgula; avaliação estrutural de alternativas de suporte para IDs já autorizados; tetos em política/registro em memória; relatórios preparados antes da publicação exclusiva. Todos são componentes isolados: a próxima tarefa integradora continua sendo uma porta de leitura com autorização antes de ranking/expansão e divulgação coordenada. Ver riscos, testes e detalhes de portabilidade em `DEVELOPMENT_STATUS.md`.
