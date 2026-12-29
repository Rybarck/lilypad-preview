# 01 — Arquitetura e workflows

Atualização: ADR 017 adiciona expansão interna limitada sobre grafo construído após filtragem de fontes pela autoridade em memória. O resultado é restrito ao host e não oferece publicação coordenada nem Atlas autorizado.

Atualização: ADR 016 descreve chat local com StateGraph, histórico/checkpoints SQLite e recuperação híbrida existente. O fluxo é restrito a dados não sensíveis e ainda não implementa a fronteira protegida, Atlas ou ProcessRAG autorizados.

Atualização: ADR 014 introduz um fluxo experimental e opt-in de extração estruturada, índice semântico em memória, fusão híbrida e resposta com citações usando Ollama local. Opera somente sobre corpus pré-autorizado e não sensível, sem integração com a autoridade ou publicação protegida; não é ProcessRAG.

## Princípios
Modelos e armazenamento intercambiáveis. Núcleo determinístico onde possível; LLM para extração estruturada, interpretação e síntese quando útil. Separar fatos, hipóteses e observações. Documentos e spans originais são fonte de evidência; grafo e embeddings são índices derivados e reconstruíveis. Todos os índices precisam identificar a revisão do corpus utilizada.

```mermaid
flowchart TD
  D[Documentos + metadados + logs opcionais] --> I[Ingestion / parsing]
  I --> C[Chunking e proveniência]
  C --> V[Índice textual e vetorial]
  C --> X[Extração estruturada]
  X --> E[Resolução de entidades e validação]
  E --> A[Knowledge Atlas]
  E --> P[Process graph candidates]
  P --> A
  Q[Consulta + identidade + orçamento] --> R[Query interpretation]
  R --> A
  R --> V
  A --> H[Process-Aware Retrieval]
  V --> H
  H --> S[Evidence bundle + gaps + trace]
  S --> L[LangChain / LangGraph adapter]
  L --> O[Resposta fundamentada ou insuficiência]
  S --> U[Nexus Studio / benchmark]
```

## Fronteiras de módulos
| Camada | Entrada | Saída |
|---|---|---|
| Ingestion | arquivos, identidade da fonte, versões e ACL | Document, Chunk, EvidenceSpan |
| Extraction | chunks autorizados | candidatos tipados com proveniência |
| Resolution | candidatos e entidades existentes | IDs canônicos e aliases, conflitos |
| Atlas | entidades e relações válidas como candidatos | grafo, comunidades, rotas e vizinhanças |
| ProcessRAG | consulta, grafo, índices, principal, orçamento | EvidenceBundle |
| Integration | EvidenceBundle | contexto para geração ou retriever compatível |
| Evaluation | queries, ground truth, outputs e trace | relatório com medidas reais |
| Studio | dados públicos/sintéticos ou autorizados | exploração e trace visual |

## Workflow de ingestão
1. Registrar fonte, conteúdo, versão, hash e classificação de acesso.
2. Extrair texto mantendo offsets/página/seção; separar chunks por limites semânticos e preservar IDs.
3. Gerar índice textual e embeddings; cache por conteúdo e configuração do modelo.
4. Extrair entidades, papéis, sistemas, regras, passos e dependências com evidências.
5. Resolver aliases e duplicidades com regras conservadoras; marcar ambiguidades.
6. Validar schemas, apontadores e compatibilidade com versões/ACL.
7. Construir grafo de conhecimento e candidatos a processos; publicar snapshot consistente.

## Workflow de consulta
1. Receber consulta, principal, tenant, `as_of` opcional e orçamento.
2. Identificar intenção e possíveis processos sem depender de uma classificação única rígida.
3. Recuperar candidatos híbridos dentro dos limites de autorização.
4. Explorar vizinhanças de processos e comunidades, identificando obrigações de informação.
5. Buscar evidências adicionais por lacuna; avaliar validade, autoridade e contradições.
6. Selecionar evidências dentro do orçamento; reconstruir dependências apenas quando sustentadas.
7. Encerrar por cobertura, ausência de progresso ou orçamento. Retornar resultado parcial se necessário.
8. Opcionalmente, sintetizar resposta via LLM, com citações, restrições e lacunas.

## LangGraph (proposta)
Nós: `interpret_query`, `seed_retrieval`, `expand_graph`, `evaluate_coverage`, `targeted_retrieval`, `assemble_context`, `respond`. Estado contém principal imutável, snapshot, orçamento, candidatos, evidências, lacunas e trace. A aresta condicional continua apenas se há orçamento e progresso possível. LangGraph não substitui algoritmos do Atlas nem autorização do motor. O SDK deve funcionar também sem LangGraph.

## Infraestrutura inicial
Começar com arquivos locais + NetworkX + índice textual simples; embeddings opcionais por interface. Persistência local por snapshot e SQLite quando necessário. Introduzir Qdrant/Neo4j por adapters depois de medir gargalos. Não exigir microserviços para a primeira demonstração.

## Laboratório local e evolução do Studio
O protótipo atual utiliza `LocalLab` em memória, parser UTF-8 existente, pontuação por termos compartilhados ou BM25 e extração textual limitada de candidatos. O Studio em loopback consome esse serviço Python; texto e resultados reais são renderizados como dados. Um avaliador offline separado compara IDs de predições já geradas com gold, sem chamar retrieval. Não há autenticação, tenant, ACL, snapshots ou persistência. Este caminho é restrito a corpus autorizado não sensível e não substitui as portas seguras do motor. Etapas não implementadas não apresentam progresso inventado.

Próximas integrações: workspaces persistentes e fontes protegidas após autorização efetiva; eventos reais de ingestão, extração, embeddings e construção de grafo; exploradores de Atlas/processos e trace somente sobre resultados autorizados; comparação de estratégias sob mesmo modelo e orçamento; configuração server-side de providers, limites e segredos. Sem etapa ou medição disponível, retornar estado indisponível. Provedores externos e locais devem satisfazer interfaces independentes e credenciais nunca devem ser enviadas ao navegador.

Blocos experimentais isolados: `nexus.storage` valida snapshots imutáveis de um tenant, com uma revisão por documento e hash determinístico; `nexus.security` oferece grants em memória e sessões emitidas por host confiável, invalidadas ao mudar a política. Não são store autorizado nem publicação coordenada. Snapshot fixa dados, não permissões históricas; todo acesso futuro deve aplicar política atual e resolver IDs de evidência no namespace do tenant/snapshot. Ver ADR 008.

Um leitor interno combina snapshot e política para verificar grant e integridade de um span antes de retorná-lo ao host. O escopo associado à revisão é histórico e não acompanha reclassificação/exclusão atual; ausência de publicação coordenada também impede exposição a clientes. Não é integração segura do motor. Ver ADR 009.

Atualização: um registro em memória mantém classificação atual ou remoção por tenant/documento. O leitor exige acesso aos escopos atual e histórico e verifica a revisão do registro novamente após a leitura. Política e registro não compartilham transação; a checagem não constitui divulgação segura. Ver ADR 010.

Protótipo adicional isolado: uma autoridade em memória serializa grants, classificação e commit de um único span em outbox interna. O commit não é entrega; o transporte posterior precisa de garantia coordenada com revogação. Não satisfaz `AuthorizedPublisher`. Ver ADR 011.

O builder interno `nexus.atlas.graph` produz nós por igualdade textual exata e arestas candidatas REQUIRES de spans verificados no snapshot. Não é um GraphStore autorizado e não expõe travessia. Os schemas experimentais em `nexus.process.conditions` representam condições e ramos sem executar predicados; não substituem verificação de suporte e ACL. Ver ADR 012.
