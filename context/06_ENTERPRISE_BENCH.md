# 06 — EnterpriseBench / Axiom Industries

## Propósito
Avaliar se Knowledge Atlas e ProcessRAG melhoram recuperação de conhecimento operacional, não apenas se produzem respostas plausíveis. Axiom Industries é uma empresa fictícia; nenhum documento ou resultado representa empresa real.

## Corpus
Seis departamentos: HR (onboarding, desligamento), IT (acesso, incidentes), Finance (pagamento, reembolso), Procurement (fornecedores, compras), Legal (políticas, compliance) e Operations (logística e serviços). Gerar documentos de políticas, manuais, FAQ, mensagens fictícias, documentação de sistemas, tickets e logs opcionais com case ID, atividade e timestamp. Incorporar versões antigas, conflitos, exceções, aliases, regras compartilhadas e distrações semanticamente similares. Logs representam eventos observados, não necessariamente processos autorizados.

## Escalas propostas
| Configuração | Documentos | Processos | Objetivo |
|---|---:|---:|---|
| smoke | 12–30 | 3–5 | testar contratos e fluxo completo |
| small | 100 | 10 | desenvolvimento inicial |
| medium | 1.000 | 50 | avaliação principal proposta |
| large | 10.000 | configurável | escala |
| stress | 100.000 | configurável | meta futura, não capacidade comprovada |

## Geração e ground truth
1. Gerar definição canônica de processos com ordem parcial, regras, condições, versões e papéis, usando seed fixa.
2. Distribuir proposições entre documentos independentes, inclusive textos que não mencionem o nome do processo alvo. Gerar negativos plausíveis.
3. Criar perguntas, anotações de spans relevantes e respostas esperadas, registrando relações corretas e informações impossíveis de conhecer.
4. Exportar corpus e ground truth em diretórios separados. Nenhum algoritmo de recuperação pode consultar rótulos, arquivos de respostas, templates ocultos ou metadados que vazem a solução.
5. Separar treino/calibração, desenvolvimento e teste por famílias de processos/templates quando possível. Usar seeds diferentes e evitar paráfrases quase duplicadas entre splits.
6. Auditar exemplos manualmente para verificar se gold labels são de fato sustentados pelo corpus. Registrar versões do gerador e hash do dataset.

## Categorias de perguntas
Fato simples, processo completo, requisitos, diagnóstico, multi-hop/cross-department, exceção condicional, versões temporais, fontes conflitantes, alias ambíguo, pergunta não respondível e tentativa de acesso indevido. Incluir cenários em que a busca vetorial basta e outros em que relações distribuídas são necessárias.

## Baselines
| Estratégia | Descrição |
|---|---|
| Vector RAG | top-k por similaridade de embeddings |
| Hybrid RAG | texto + vetores, fusão de rankings |
| Graph-based RAG | expansão genérica por grafo, sem lógica procedural |
| ProcessRAG | expansão e cobertura de obrigações, sem roteamento hierárquico |
| ProcessRAG + Atlas | abordagem completa |

A baseline de grafo interna não deve ser anunciada como implementação idêntica ao Microsoft GraphRAG. Se comparar implementação externa, documentar versão e configuração.

## Métricas
- Evidence recall/precision: spans ou IDs relevantes recuperados contra gold, com granularidade explícita.
- Step precision/recall/F1: passos sustentados corretamente retornados.
- Dependency F1: relações tipadas recuperadas contra ordem parcial esperada; distinguir arestas diretas e transitivas.
- Rule coverage: fração de regras obrigatórias recuperadas; policy compliance: violações nos resultados.
- Answer correctness e unsupported claim rate: avaliar respostas quando houver síntese; documentar avaliador, calibração e amostra humana.
- Abstention: acertos/erros de recusa ou insuficiência em perguntas não respondíveis.
- Security: nenhum vazamento de conteúdo, IDs sensíveis ou relações em respostas, caches ou traces.
- Recursos: latência p50/p95, chamadas LLM, tokens, nós explorados, tamanho de índices, tempo/custo de ingestão e retrieval.

Reportar médias e dispersão por categoria, seeds e intervalos de incerteza quando adequados; separar tempo frio/quente e custo de indexação do custo de consulta. Mesmo orçamento de contexto, modelo de geração e conjunto de perguntas para comparações principais. Não ocultar falhas ou escolher apenas exemplos favoráveis.

## Artefatos e comandos (propostos)
`benchmarks/enterprisebench/{generator.py, runner.py, metrics.py, configs/, reports/}`; `datasets/axiom-industries/corpus/`; ground truth isolado em `benchmarks/enterprisebench/ground_truth/` ou artefato restrito. CLI planejada: `nexus bench generate --seed 42 --size small` e `nexus bench run --config ...`. Implementar depois de definir contratos.

O runner futuro deverá ser compartilhado entre CLI e Studio, permitir ablações dos componentes individualmente e exportar configurações, resultados e métricas observadas em JSON e CSV. A demo lexical atual não é dataset de benchmark nem contém gold ou resultados de avaliação.

Existe um avaliador offline de IDs exatos em `../src/nexus/evaluation/`; ele recebe predições já geradas e gold em arquivos separados, calcula precisão/recall/F1 e exporta JSON/CSV. Não gera dataset, executa estratégias, prova isolamento do processo produtor ou verifica ACL; não é EnterpriseBench completo.
