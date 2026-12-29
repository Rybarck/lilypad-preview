# 12 — Pesquisa, decisões e riscos

ADR 021 registra a integração experimental Codex Browser via app-server, seus controles e os limites da auditoria local de ferramentas. Inferência e compatibilidade Free ainda não foram verificadas com contas reais.

ADR 020 registra o mapa local de documentos, trechos rastreáveis e relações candidatas, além das alternativas Cytoscape.js e Sigma.js pesquisadas para visualização.

ADR 019 registra a integração local com Sign in with ChatGPT, credenciais cifradas pelo sistema operacional e a separação entre autorização de identidade, escopo de uso de assinatura e provider de embeddings. O protocolo foi implementado sem copiar o DevKit; OAuth e inferência reais permanecem pendentes de verificação manual.

ADR 017 registra expansão interna limitada sobre grafo construído após filtragem por grants; não constitui entrega autorizada nem conclusão do Atlas.

ADR 016 registra o desenho do chat e as fronteiras de confiança; fontes do LangGraph para [persistência](https://docs.langchain.com/oss/python/langgraph/persistence) e [streaming](https://docs.langchain.com/oss/python/langgraph/streaming) foram consultadas. Não há validação com um modelo real nesta etapa.

ADR 015 registra integração OpenRouter, configuração da chave pela interface ou ambiente, chave restrita ao backend em memória e limites; catálogos e inferência ainda não foram verificados com conta real nesta etapa.

ADR 014 descreve o primeiro fluxo semântico opt-in e os limites de segurança e validação. A implementação usa os endpoints documentados pelo Ollama; não foi executado modelo real nem avaliação comparativa.

ADR 013 registra a busca lexical interna pré-filtrada e a revalidação por epoch, bem como as limitações de deadline e divulgação. Não constitui publicação autorizada.

## Estado das decisões
| Tema | Status | Registro |
|---|---|---|
| Knowledge Atlas + ProcessRAG | direção estabelecida | núcleo inicial do projeto |
| Framework Python reutilizável | direção estabelecida | engine independente da interface |
| NEXUS / Axiom / EnterpriseBench | proposta | nomes provisórios, disponibilidade não verificada |
| PAR com cobertura de obrigações | hipótese | medir contra baselines |
| Grafo hierárquico com fallback | hipótese | testar recall e custo |
| NetworkX / local-first | proposta | reduzir infraestrutura do MVP |
| Neo4j / Qdrant | proposta futura | adotar conforme necessidade medida |
| LLM, embeddings e licença | pendente | escolha do arquiteto com justificativa |
| Ontologia e contratos exatos | proposta | revisar antes de paralelizar |
| Execução de processos | fora do MVP | somente recuperação e explicação |

## Leituras iniciais para o agente arquiteto
Pontos de partida, não revisão bibliográfica concluída neste pacote. Conferir documentação atual, artigos e licenças diretamente antes de implementar.

- Microsoft GraphRAG: https://github.com/microsoft/graphrag — comunidades, local/global/DRIFT search; investigar sobreposição com Atlas.
- RAPTOR: https://arxiv.org/abs/2401.18059 — recuperação hierárquica de resumos.
- LangGraph: https://github.com/langchain-ai/langgraph — runtime com estado e caminhos condicionais.
- LangChain: https://github.com/langchain-ai/langchain — retrievers, modelos e integração.
- PM4Py: https://github.com/process-intelligence-solutions/pm4py — mineração de processos em event logs; distinguir logs observados de regras normativas.
- BPMN e Petri nets — representação de precedência, paralelismo, condições e loops.
- Hybrid retrieval, reciprocal rank fusion, MMR, multi-hop retrieval, entity resolution, graph traversal, evidence coverage e avaliação de RAG.

O agente deve produzir uma matriz de comparação: problema abordado, representação, algoritmo, fontes de evidência, acesso, custo, baselines e limitações. Propor hipótese testável em vez de afirmar que nenhum sistema existente resolve o problema.

## Riscos e respostas
| Risco | Mitigação inicial |
|---|---|
| Extração inventa relações | spans obrigatórios, status candidato, validação e testes |
| Atlas roteia para setor errado | multi-rota, expansão transversal e fallback limitado |
| Merges de entidades incorretos | IDs estáveis, aliases, regras conservadoras |
| Processo incompleto parece completo | lacunas e suficiência relativa às obrigações descobertas |
| Conflitos de versões | autoridade/vigência explícitas, reportar conflito |
| Custo de indexação por LLM | cache, batches, medir qualidade vs custo |
| Benchmark favorece o próprio método | splits independentes, gold isolado, baselines justos, ablações |
| Vazamento por grafo ou resumo | autorização em toda etapa, testes de cache/traversal |
| Interface parece funcional sem motor | trace real, identificar mockups e fixtures |
| Projeto cresce sem validar hipótese | vertical slice e gates de roadmap |

## Proveniência deste contexto
Consolidação da conversa sobre RAG empresarial e agentes que entendem processos, incluindo o arquivo de contexto do projeto `Post sobre agentes de IA.txt` e a decisão de iniciar por Knowledge Atlas e ProcessRAG. Foram acrescentadas propostas de engenharia (contratos, schemas, ACL, gates, benchmark, handoff). Não houve implementação do motor, criação de repositório remoto, pesquisa bibliográfica completa nem benchmark executado nesta entrega.

Manter este arquivo atualizado com ADRs e decisões reais ao longo do desenvolvimento. Sugestões deste pacote podem ser revisadas quando houver evidência técnica, sem perder os objetivos e restrições fundamentais.

## Laboratório local — 25/11/2026
`../docs/adr/006-local-lab.md` registra a decisão de disponibilizar um laboratório efêmero de busca lexical antes do pipeline procedural. Ele é uma ferramenta experimental isolada, sem ACL ou comparação medida, e não altera os requisitos de autorização do motor.

## Extração conservadora e avaliação — 25/11/2026
`../docs/adr/007-candidate-extraction-and-evaluation.md` registra o extrator textual de candidatos, a segunda baseline lexical e o avaliador de IDs. Nenhum deles valida a hipótese do ProcessRAG ou implementa segurança de produção.

## Snapshot e política experimental — 25/11/2026
`../docs/adr/008-snapshot-policy.md` registra os blocos em memória e a necessidade de integração autorizada e publicação coordenada antes do retrieval protegido.

## Leitura interna de spans — 25/11/2026
`../docs/adr/009-internal-span-reader.md` registra o leitor parcial, o risco de escopo histórico e o requisito de coordenação transacional na publicação.

## Classificação atual — 25/11/2026
`../docs/adr/010-current-source.md` registra a integração experimental do estado atual das fontes e os limites de concorrência que permanecem.

## Commit interno — 25/11/2026
`../docs/adr/011-internal-evidence-commit.md` registra a autoridade unificada experimental e a diferença entre fila interna e entrega autorizada.

## Construção inicial do Atlas — 25/11/2026
`../docs/adr/012-internal-atlas.md` registra o builder interno e os schemas declarativos; o grafo não é uma visão autorizada nem recuperação procedural.

## Robustez de suporte e componentes locais — 25/11/2026
A avaliação estrutural de grupos reutiliza a semântica existente de AND dentro e OR entre grupos; não altera autorização nem validação das fontes. A extração rejeita conservadoramente segmentos com ponto e vírgula. Os limites locais de memória e a preparação de relatórios em arquivos temporários não substituem os gates arquiteturais já registrados; a exportação depende de hard links e não publica o par atomicamente. Resultados de testes e limitações em `../DEVELOPMENT_STATUS.md`.


## Atualização arquitetural — 25/11/2026

A fundação posterior a este pacote está documentada em `../FOUNDATION.md`, `../docs/ARCHITECTURE.md`, `../docs/RESEARCH.md`, `../docs/BENCHMARK.md` e nos ADRs em `../docs/adr/`. Os contratos iniciais estão em `../src/nexus/core/`. Esses artefatos detalham propostas e decisões; não significam que o motor, a autorização, o benchmark ou a hipótese técnica já estejam implementados ou validados. Em caso de divergência técnica com este contexto original, registrar a divergência e consultar os ADRs e o integrador; `AGENTS.md` permanece a instrução compartilhada do projeto.


ADR 023 descreve a extração limitada de candidatas condicionais, exceções e alternativas sobre fontes selecionadas, sem avaliação semântica ou autorização.

ADR 024 registra commit interno atômico de lotes de spans e deixa explícito que não constitui publicação coordenada ou autorização de entrega.

ADR 025 registra identificação local limitada de candidatos de divergência literal com ambas as evidências, sem resolução de autoridade ou validação semântica.

ADR 026 registra resolução opcional de aliases revisados na travessia interna do mesmo snapshot filtrado, sem autenticação do revisor nem publicação protegida.

ADR 027 registra curvas multiplex e controles visuais locais, aproximação Barnes–Hut, medições sintéticas e limites de inspeção e simulação.

ADR 028 registra orçamento cumulativo opcional e deadline cooperativo para busca e expansão internas; parsing e construção não são interrompíveis e a publicação protegida continua pendente.

ADR 029 registra o índice de referências explícitas e sua integração experimental
ao Studio local. Ele não fornece autorização para dados protegidos nem remove os
limites do corpus local; a compatibilidade com Obsidian é parcial.

ADR 030 registra projetos locais persistentes para organizar fontes e conversas, sem autenticação, ACL ou isolamento multiusuário. O servidor síncrono é pressuposto dessa implementação.

ADR 031 registra a composição interna de busca e expansão com orçamento compartilhado e resultado parcial em caso de exaustão. Ela permanece restrita ao host confiável e não fornece publicação protegida nem ProcessRAG completo.

ADR 032 registra avaliação temporal conservadora em consultas internas: limites conhecidos excluem revisões fora da vigência, enquanto limites ausentes permanecem desconhecidos. O snapshot não escolhe versões históricas ausentes.

ADR 033 introduz candidatas condicionais e alternativas rastreáveis no bundle interno versão 1.1, sem execução ou conversão em requisitos incondicionais.

ADR 034 registra buscas por obrigações fornecidas pelo host e comparação de previsões prévias, com a validação semântica e o isolamento do gold ainda pendentes.

ADR 035 registra a interface opt-in de revisão semântica no host, com fontes verificadas, decisões atribuídas ao revisor e sem alterar automaticamente o bundle; não há revisor real validado.

ADR 039 registra a integração experimental local do LightRAG com indexação incremental, projeção do grafo, busca e pastas. A validação utilizou providers sintéticos; autorização de dados protegidos, teste com modelo real e avaliação de qualidade continuam pendentes.

ADR 040 registra o uso dos providers Codex Legacy e ChatGPT conectados com embeddings multilíngues locais. A execução local dos embeddings foi verificada; inferência com contas reais segue sem validação.

ADR 041 registra fila local de indexação em segundo plano, pendências persistidas e retomada após reinício, mantendo a publicação consistente e o isolamento local entre projetos.

ADR 036 registra commit de entrega a capacidade do destinatário dentro do mesmo processo e avaliador de decisões de revisão; não há publicação de rede nem avaliação de revisor real.
