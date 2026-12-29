# 11 — Handoff para agentes

Mais recente: chat e memória locais descritos no ADR 016; não há autenticação ou ACL. Prossiga com segurança e ferramentas reais antes de declarar o agente completo.

Mais recente: provider OpenRouter e catálogos no Studio, ver `../docs/adr/015-openrouter.md`. Testes usam doubles; validação real e segurança de dados protegidos pendentes.

Mais recente: experimento de IA Ollama descrito em `../docs/adr/014-semantic-ai-experiment.md` e exemplo sintético em `../examples/ollama_semantic_demo.py`. Sem modelo real executado; manter os gates de autorização e avaliação.

Mais recente: busca lexical interna pré-filtrada na autoridade em memória; ver ADR 013 e `../DEVELOPMENT_STATUS.md`. Não é segura para divulgação externa. Suíte integrada: 97 testes offline.

Atualização 26/11/2026: consulte `../DEVELOPMENT_STATUS.md` para a expansão experimental de candidatos em corpus pré-autorizado, comparação lexical exploratória no Studio, limite de chunks e testes integrados. Autorização e publicação coordenada continuam sendo gates.

Atualização mais recente: leia `../DEVELOPMENT_STATUS.md` e `../HANDOFF.md`. Há um avaliador estrutural de grupos de suporte para IDs já autorizados, limites nos componentes locais de política/fontes e correção conservadora de ponto e vírgula no extrator. Não são retrieval autorizado nem ProcessRAG. O avaliador de relatórios requer hard links e não publica o par atomicamente; siga as limitações documentadas antes de integrar outros consumidores.

## Prompt 1 — agente arquiteto (primeiro)

Atue como principal AI architect e research engineer. Estamos criando um projeto novo chamado NEXUS, um motor de inteligência organizacional open source baseado em Knowledge Atlas e ProcessRAG. Leia AGENTS.md e todos os arquivos em context/ antes de tomar decisões. O contexto descreve propostas, não um sistema existente.

Inspecione o repositório. Pesquise abordagens existentes de GraphRAG, RAPTOR, hybrid retrieval, process mining, recuperação multi-hop e agentic RAG. Valide a diferenciação e registre referências e limitações. Não reivindique novidade sem evidência.

Defina a arquitetura, schemas, contratos entre módulos, ontologia e representação de processos com precedência parcial, condições e proveniência. Especifique o PAR e HKR com pseudocódigo, critérios de parada e avaliação. Avalie a stack proposta e escolha infraestrutura mínima para o MVP. Crie ADRs para decisões importantes. Especifique o benchmark sintético sem vazamento de ground truth, testes de segurança e critérios de aceite.

Crie a fundação mínima do repositório e contratos compartilhados. Produza um plano de trabalho em paralelo com ownership por agente, dependências e gates de integração. Não priorize UI. Entregue arquitetura e resultados de testes reais; declare bloqueios e escolhas. Se executar implementação adicional, concentre-se na fatia vertical do roadmap.

## Prompt 2 — agente líder de desenvolvimento (após arquiteto)

Atue como lead engineer. Leia AGENTS.md, context/ e os ADRs/contratos criados pelo arquiteto. Antes de delegar, confirme que contratos existem e são coerentes; resolva inconsistências. Organize o desenvolvimento em tarefas independentes, distribua a especialistas e coordene a integração. Não delegue a mesma área de código simultaneamente sem combinar ownership.

Implemente a primeira fatia vertical: corpus → ingestão → extração → Atlas → ProcessRAG → EvidenceBundle → exemplo e testes. Priorize funcionalidade real, modularidade, autorização, proveniência e reprodutibilidade. Execute testes ao integrar cada módulo, rode testes end-to-end e documente comandos de uso. Não invente outputs de LLM ou benchmarks. Use fake apenas explicitamente em testes e reporte limitações quando não houver chave de API.

## Distribuição sugerida de subagentes

| Agente | Ownership sugerido | Entrega |
|---|---|---|
| Core / integration | core/, configuração, contratos | interfaces, schemas, integração final |
| Ingestion & extraction | ingestion/, extraction/ | parser, chunks, spans, candidatos, aliases |
| Knowledge Atlas | atlas/, graph adapter local | grafo, comunidades, routing e trace |
| ProcessRAG | processrag/ | reconstrução, obrigações, seleção, lacunas |
| Benchmark | benchmarks/, datasets/ | gerador, gold isolado, baseline, métricas |
| Security & QA | security/, tests/security/ | política, testes de isolamento e regressões |
| Studio (fase posterior) | apps/studio/ | exploração e traces reais, sem dados inventados |

Cada agente lê os arquivos de contexto pertinentes. Não alterar contratos de outro módulo sem coordenação. O integrador revisa mudanças de core, autenticação e interfaces públicas.

## Template de tarefa para subagente
```text
Objetivo:
Contexto a ler:
Arquivos sob sua responsabilidade:
Contratos de entrada/saída:
Dependências e bloqueios:
Critérios de aceitação:
Testes obrigatórios:
Fora do escopo:
Entrega: mudanças, testes executados, resultados, limitações e próximos passos.
```

## Template de handoff ao encerrar
```text
Status: complete / partial / blocked
Implementado:
Arquivos:
Testes e comandos executados:
Resultados observados:
Decisões assumidas / ADRs:
Limitações e riscos:
Pendências para integrador:
```
