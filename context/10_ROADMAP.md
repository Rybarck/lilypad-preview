# 10 — Roadmap e critérios de aceite

Fases propostas, não estimativas de prazo. Cada fase deve entregar código/testes reproduzíveis e registrar decisões/limitações. Priorizar uma fatia vertical em vez de desenvolver todos os módulos isoladamente antes de integrar.

| Fase | Entregável | Gate |
|---|---|---|
| 0 Foundation | pesquisa, schemas, ADRs, estrutura, fixtures | contratos revisados, ambiente de teste local |
| 1 Vertical slice | ingestão → extração → grafo → recuperação → bundle | exemplo end-to-end com evidências e testes |
| 2 Knowledge Atlas | aliases, comunidades, multi-rota e expansão | rotas alteram candidatos; ACL e fallback testados |
| 3 ProcessRAG | reconstrução, dependências, PAR e lacunas | relações sustentadas, limites e conflitos testados |
| 4 EnterpriseBench | gerador, baselines, runner, métricas | relatório reproduzível com splits e ablações |
| 5 Nexus Studio | desenvolvimento progressivo: laboratório lexical inicial, seguido de exploração e trace reais | demo conectada ao motor e segura |
| 6 Release | SDK, exemplos, docs, licença | instalação verificável e limitações publicadas |

## Primeiro milestone: MVP verificável
- Corpus pequeno sintético, com processo de acesso/onboarding e pelo menos dois processos distratores; evidências distribuídas por diferentes documentos.
- Parser inicial de Markdown/texto com spans estáveis. PDF/DOCX podem vir depois.
- Extração estruturada por provider (LLM opt-in), com fixture/fake apenas nos testes; validar ao menos uma extração de documentos reais sintéticos no exemplo de integração com modelo quando houver credencial.
- Índice textual e grafo local; baseline híbrida quando embeddings estiverem disponíveis. Separar resultados de baseline textual e vetorial.
- Reconstruir pré-requisitos sem inventar ordem; PAR recupera evidências por expansão e cobertura.
- SDK/CLI retorna JSON com processo candidato, regras, lacunas, evidências e trace; execução de ações empresariais desabilitada.
- Testes de ausência de dados, conflito, ordem parcial, ACL, orçamento, aliases e grafo cross-department.

## Ordem de implementação sugerida
1. Arquiteto define contratos e dados de exemplo.
2. Agentes de ingestão e Atlas constroem produtores do grafo em paralelo com benchmark smoke e testes de segurança, respeitando contratos.
3. Agente ProcessRAG implementa reconstrução e recuperação com fixtures acordadas; integra dados reais do pipeline quando disponíveis.
4. Integração, testes end-to-end, análise de erros e revisão de arquitetura.
5. Aumentar dataset e comparar algoritmos; introduzir serviços persistentes somente após observar gargalos.

## Definition of done de cada tarefa
Código implementado, testes relevantes executados, documentação de API atualizada, outputs e limitações registrados, nenhuma violação de segurança conhecida sem registro, nenhuma métrica simulada apresentada como medida. Se faltar credencial ou infraestrutura, relatar exatamente o que não foi possível testar.

## Experiência de experimentação
- Chat local experimental: StateGraph, SQLite/checkpoints, resumos limitados, streaming direto e evidências; precisa de testes com modelo real, autorização, ferramentas de Atlas/ProcessRAG e isolamento. Ver ADR 016.
- OpenRouter experimental: catálogo e seleção independente de modelos de chat e embeddings pelo painel de controle do Studio; a chave pode vir do ambiente ou da interface e fica no backend em memória. Sem autenticação multiusuário, ACL ou limite cumulativo de custo. Ver ADR 015.
- Experimento de IA: adaptador Ollama, extração estruturada com spans, busca vetorial/híbrida e geração citada em corpus sintético; falta validação com modelo real, autorização e comparação com gold. Ver ADR 014.
- Avanço posterior: busca lexical interna pré-filtra registros pela autoridade em memória e invalida resultados após alteração de política; não possui deadline nem entrega coordenada. Ver ADR 013; o gate de recuperação autorizada permanece aberto.
- Atualização 26/11/2026: comparação exploratória de sobreposição e BM25 no Studio e expansão local limitada de candidatos por igualdade textual na API Python. Não são benchmark, travessia autorizada ou ProcessRAG. O parser limita chunks para controlar recursos.
- Agora: quickstart offline, demo sintética, importação temporária, duas buscas lexicais, inspeção de evidências e extração de requisitos candidatos de gramática estreita; sem alegar conclusão da fatia procedural. Um avaliador offline de IDs é componente inicial, não um benchmark completo.
- Fundação parcial de segurança: snapshots textuais e grants/sessões em memória existem separadamente; falta integrá-los com filtros prévios e publicação atômica com revogação, antes de usar corpus protegido ou expandir grafo autorizado.
- Leitura interna parcial de spans integra snapshot e grants; requer registro de classificação atual por documento e publicação atômica antes de dados protegidos. Índices e grafo ainda não aplicam essa política.
- O registro atual de fonte e sua verificação interna foram implementados em memória; falta coordenação transacional de grants, classificação e divulgação, além de filtros nos índices e no grafo.
- Uma autoridade experimental serializa grants, classificação e inserção de um span em fila interna; falta entrega transacional ao destinatário, autenticação e suporte a múltiplas evidências. Nenhuma publicação protegida foi implementada.
- Construção interna do Atlas iniciada por extração limitada de `REQUIRES` com spans; schemas de condições/ramos disponíveis. Faltam travessia e visualização autorizadas, suporte a aliases e expansão procedural.
- Avaliação estrutural limitada de alternativas de suporte disponível para IDs previamente autorizados; falta integrá-la a leitura e recuperação seguras e validar o conteúdo. O extrator agora descarta conservadoramente unidades com ponto e vírgula.
- Política e registro em memória têm limites de capacidade, sem autenticação ou entrega coordenada. Relatórios offline exigem hard links e a publicação do par não é atômica.
- Após autorização e snapshots: workspaces e fontes persistentes, ACL, eventos reais dos estágios, Atlas e Process Explorer; importação de documentos próprios autorizados.
- Após estratégias funcionais: playground comparativo com mesmo modelo e orçamentos equivalentes; mostrar fontes, caminhos, processos, regras, lacunas, latência e tokens efetivamente medidos.
- EnterpriseBench: datasets sintéticos reproduzíveis de diferentes escalas; perguntas factuais, procedurais, multi-hop, temporais, diagnósticas, exceções, conflitos, acesso e insuficiência. Isolar gold do retrieval; CLI e UI compartilham runner, ablações configuráveis e exportação JSON/CSV.
- Configuração: interfaces independentes para modelos locais/externos, embeddings, rerankers e estratégias; orçamentos de tokens, iterações e custo; segredos apenas no backend. Cada capacidade é liberada após implementação e testes, sem métricas ou progresso artificiais.

## Backlog posterior (não MVP)
Knowledge Compiler, skills executáveis autorizadas, Process Mining com logs reais, Cognitive Retrieval avançado, Semantic Dependency Engine, versionamento tipo Git, conectores empresariais, IPM/GLPi, produto SaaS e monetização. Não permitir que esse backlog desvie a primeira prova de recuperação procedural.
