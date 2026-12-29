# EnterpriseBench: protocolo de avaliação e execução paralela

**Estado:** especificação proposta; não há resultados medidos neste documento. A implementação do benchmark depende da integração do motor. Axiom Industries e todos os seus processos são fictícios. O corpus sintético mede comportamento em cenários controlados, não comprova generalização, segurança completa ou desempenho em empresas reais.

## Pergunta e hipótese

Avaliar se recuperação orientada a processos, dependências e cobertura das obrigações identificadas melhora a recuperação de evidências e a reconstrução procedural em relação a baselines sob orçamento comparável. Isto é uma hipótese testável; os nomes Atlas, HKR e PAR não implicam novidade científica nem superioridade.

Antes de uma campanha, registrar num arquivo de configuração versionado: hipótese, população de consultas, estratégia principal e comparação, métrica principal, regras de desempate, métricas secundárias, divisões, sementes, orçamentos, versões e análise pretendida. Escolher a métrica principal entre as abaixo conforme a pergunta do estudo. Não calibrar pesos nem selecionar exemplos no conjunto de teste final.

## Artefatos e fronteiras

- **Corpus:** documentos sintéticos versionados, metadados de fonte/tenant/ACL, datas de vigência, documentos distratores e respectivas revisões. Contém somente informação a que um indexador normal teria acesso; não contém rótulos, identificadores de resposta, templates ocultos ou sinalizadores que indiquem relevância.
- **Consultas públicas do experimento:** ID opaco, texto, principal de teste, `as_of` e orçamento. Categoria e respondibilidade são informações de avaliação e não entram no request do motor.
- **Gold isolado:** por consulta e principal, registra spans de evidência aceitáveis, relações diretas tipadas e orientadas, passos, condições, conflitos esperados e respondibilidade; registra também fatos explicitamente desconhecidos e alternativas válidas. Um avaliador separado recebe o gold somente depois de o motor salvar suas predições. O gold não integra API, índices, metadados de recuperação, prompts ou diretórios montados no processo do motor.
- **Manifesto da execução:** revisão/hash do corpus e do gold, versão e seed do gerador, divisão e lista de IDs, versão/configuração de cada estratégia, versão de código e dependências, modelo/embeddings quando usados, orçamento, política/snapshot, ambiente e data. Registrar falhas e respostas ausentes; não descartá-las silenciosamente.
- **Predição:** ID da consulta, resposta estruturada e status, referências de evidência com revisão e offsets, relações com tipo e direção, lacunas e conflitos relatados, motivo de parada, trace autorizado, contadores e custos. Não requer síntese textual para avaliar retrieval.
- **Relatório:** manifesto, medidas por categoria e agregado, denominadores, incerteza quando aplicável, custo de ingestão/consulta, falhas e exemplos de erro de todas as estratégias, sem revelar dados restritos.

Esses nomes definem fronteiras sem impor uma API Python específica antes de o integrador estabilizar os contratos centrais. O gold pode ser produzido e mantido num diretório fisicamente distinto, mas a separação de caminhos por si só não impede acesso: no experimento, isolar o processo do motor e os arquivos montados e verificar explicitamente que o motor não recebe o gold. Identificadores de documento e de consulta não devem codificar sua relevância. O runner compara a predição somente ao gold autorizado para o principal; o teste de vazamento também inspeciona traces, caches, contagens e relações.

## Protocolo de geração e divisões

1. Definir processos canônicos fictícios, regras, alternativas, pré-requisitos, ordem parcial, exceções e versões. Distribuir proposições entre documentos realistas, alguns sem o nome da consulta ou processo; incluir informação semanticamente parecida mas irrelevante, aliases, conflitos, dados removidos, limites de acesso e documentos de múltiplos departamentos.
2. Gerar consultas com cobertura de fato simples, processo completo, dependências, condição/exceção, cruzamento de áreas, data de vigência, conflito, ambiguidades, sem resposta, ausência de processo e acesso indevido. Incluir casos em que busca textual ou vetorial simples é suficiente e outros em que evidência necessária está distribuída.
3. Construir gold e spans a partir do conteúdo realmente publicado, não da intenção do gerador. Identificar evidências alternativas equivalentes e grupos que precisam ser vistos em conjunto. Se a regra não estiver no corpus, não considerá-la uma falha por não ter sido adivinhada; marcar lacuna somente quando há uma obrigação identificável no cenário.
4. Separar desenvolvimento/calibração e teste por famílias de processos e templates e também por documentos relacionados, não apenas por consultas. Uma paráfrase ou revisão de um mesmo processo/documento não deve atravessar fronteiras. Usar seeds distintas e verificar duplicatas textuais e estruturais. Documentar exceções e risco de contaminação, sobretudo no smoke pequeno.
5. Auditar manualmente amostra estratificada de cada categoria e divisão, incluindo os casos negativos, ACL, datas, conflitos, offsets e alternativas. Registrar protocolo de anotação, número auditado, discordâncias e correções; se houver mais de um anotador, relatar concordância e adjudicação. Não apresentar como validado um conjunto não auditado.
6. Congelar o manifesto com hashes, regenerar usando as mesmas configurações e verificar equivalência dos artefatos. Manter artefatos de teste final fora da calibração. O conjunto smoke serve ao fluxo e aos contratos; os tamanhos small/medium/large são propostas de escala, não metas já medidas.

Para avaliação temporal, distinguir data observada, ingestão e intervalo de vigência. Uma revisão antiga não contorna revogação atual. Informações conflitantes só podem ser substituídas quando uma política de autoridade/vigência explícita e aplicável justificar a decisão.

## Estratégias e comparabilidade

Implementar baseline textual local primeiro; quando embeddings estiverem disponíveis, acrescentar vetorial e híbrida por fusão de rankings. Comparar também expansão genérica de grafo, ProcessRAG sem roteamento hierárquico e ProcessRAG + Atlas. A baseline própria de grafo não é uma implementação de Microsoft GraphRAG. Uma comparação externa precisa identificar implementação, versão, configuração e limitações.

A mesma consulta, corpus e revisão, principal, política e orçamento de contexto devem ser usados na comparação principal. Quando houver síntese, manter modelo e instruções equivalentes; publicar separadamente retrieval e geração. Igualar orçamentos relevantes não implica igual custo computacional: relatar indexação, chamadas, tokens, memória, latência e custo monetário quando disponível. Declarar explicitamente orçamento, timeouts e quaisquer funções indisponíveis a uma baseline. Não transformar restrições de autorização em feature de ranking.

Ablações mínimas do método completo: sem rota do Atlas, sem expansão de dependências, sem seleção por cobertura e sem busca direcionada a lacunas. Testar também política de temporalidade/autoridade desligada apenas em corpus sintético seguro e registrar o significado da ablação. Manter os outros componentes e limites fixos; o desligamento de um componente não deve eliminar inadvertidamente também outros componentes. Relatar os casos onde a baseline venceu.

## Métricas e regras de contagem

Antes de rodar, especificar os conjuntos elegíveis por consulta e principal, a granularidade e a regra de matching. Deduplicar a mesma predição antes de pontuar. Nos casos de denominador zero, publicar `N/A` e denominador; não tratar ausência de positivos como 100% de recall. Divulgar micro e macro quando apropriado e os resultados por categoria.

| Medida | Definição operacional |
|---|---|
| Recall/precision de evidências | Entre spans elegíveis do gold e spans recuperados, calcular `TP / (TP + FN)` e `TP / (TP + FP)`. O protocolo deve fixar revisão e convenção de offsets e usar matching um-a-um documentado; explicitar se exige contenção ou limiar de sobreposição. Agrupar fontes alternativas equivalentes de forma que uma evidência válida não seja penalizada por outras equivalentes ausentes; listar casos com múltiplos spans complementares. |
| Passos e dependências | Precisão, recall e F1 de passos e arestas tipadas/direcionadas, após correspondência de entidades acordada. Medir separadamente arestas diretas e fechamento transitivo; não penalizar ou premiar uma ordenação total que o gold não sustenta. Reportar condições, alternativas e ciclos separadamente. |
| Cobertura de regras | `regras obrigatórias elegíveis sustentadas / regras obrigatórias elegíveis`, por consulta e principal. Cobertura das obrigações descobertas pelo motor não é completude global; publicar ambas separadamente quando gold permite. |
| Lacunas e abstinência | Matriz de confusão para respondível versus não respondível e medidas de precisão/recall de abstenção. Avaliar lacunas somente onde o gold estabelece obrigação avaliável; expor recusa indevida e resposta infundada. |
| Conflitos e vigência | Precisão/recall na detecção de conflitos elegíveis e contagem de resoluções incorretas; avaliar resolução apenas com política de autoridade e data explicitadas. |
| Fundamentação | Taxa de afirmações operacionais sem evidência sustentadora em amostra anotada: `afirmações não sustentadas / afirmações avaliadas`. Uma citação apontar para um span não prova suporte. Informar método, avaliador e amostragem; texto gerado é opcional. |
| Segurança | Testar vazamento de texto, IDs, relações, resumos, contagens e traces; qualquer vazamento conhecido reprova o gate e invalida comparação, em vez de ser compensado por recall. Reportar cenários executados, não um percentual como prova universal. |
| Recursos | p50/p95 de latência e n de consultas; tempo de ingestão e construção, tamanho dos índices, memória, nós/arestas visitados, tokens, chamadas, custo e timeouts. Separar condições frias/quentes e falhas; custos indisponíveis ficam marcados como não medidos. |

Conjuntos de evidência e relações autorizadas devem considerar tanto a identidade do principal quanto a política atual. Ao avaliar uma consulta de um usuário sem acesso, não usar informações secretas para criar uma resposta esperada que o motor seria incapaz e não autorizado a produzir.

## Análise e reprodutibilidade

Para cada consulta, calcular a diferença pareada entre métodos, agregando por categoria e por família. Quando houver número suficiente de famílias independentes, estimar intervalos por bootstrap agrupado pela família/processo: perguntas correlacionadas e paráfrases não são amostras independentes. Informar número de grupos, seeds, método e estimativa pontual; com smoke reduzido, limitar-se a resultados descritivos. Não escolher estatística após observar os resultados. Registrar configurações, falhas, tentativas e métodos que não produziram vantagem, além de custos e limitações do dataset sintético.

A API e comandos do benchmark ainda precisam ser implementados. Não afirmar que há gerador, runner, métricas, baseline ou experimentos funcionando apenas porque estão especificados aqui.

## Testes e critérios de aceite

- Gold não está acessível no processo que indexa ou recupera; inspeção de metadados e teste de isolamento não encontram rótulos ou atalhos para a resposta.
- Evidências, nós, caminhos, IDs, resumos, contagens e traces não revelam conteúdo sem autorização. Testar tenants distintos, ausência de ACL, caminho permitido → restrito → permitido, isolamento de cache e revogação com consulta a snapshot antigo.
- O gold utilizado na pontuação é filtrado ao principal e à política corrente. Casos sem dados, texto de prompt injection, conflito não resolvido, ciclo, timeout e limites de recursos retornam estados seguros e explícitos.
- Dois pré-requisitos paralelos não ganham uma ordem fictícia; cada dependência relevante tem evidência verificável. Testar condição não aplicável, versão supersedida, alias ambíguo e fontes alternativas.
- O runner registra todas as consultas e falhas; mesmo corpus, seeds e configurações produzem resultado reproduzível nas partes determinísticas. Componentes externos e variações de modelos são registrados e opcionais.
- Nenhum número é reportado como resultado real antes de executar avaliação. Apenas declarar a hipótese apoiada ou refutada após campanha adequada e interpretação das limitações.

## Plano de execução paralela

Contratos de core, segurança, evidências, graph traversal, orçamento e trace devem estar definidos e revistos antes de delegar desenvolvimento. O integrador é o único responsável por `core/`, interfaces públicas, configuração e ADRs; mudanças de contratos passam por ele. Caminhos são ownership proposto, sujeitos à estrutura real do repositório. Cada agente deve ter testes próprios, explicitar interfaces consumidas e devolver comandos executados, resultados observados, limitações e dependências.

| Frente | Ownership proposto | Dependências e resultado |
|---|---|---|
| Integração e core | `src/nexus/core/`, configuração, ADRs e contratos públicos | Congelar schemas, sessão autorizada, orçamento, versões e políticas; integrar e revisar contratos. |
| Ingestão e extração | `src/nexus/ingestion/`, `src/nexus/extraction/`, testes próprios | Documento/revisão e spans reproduzíveis; extratores por interface; candidatos tipados com proveniência. |
| Atlas e armazenamento de grafo | `src/nexus/atlas/`, adapter de grafo local e testes próprios | Recebe candidatos validados; apresenta busca e travessia autorizadas, com limitações e budget. |
| ProcessRAG | `src/nexus/processrag/` e testes próprios | Recebe interfaces de grafo, índice, acesso e orçamento; reconstrói dependências fundamentadas e retorna bundle com gaps/trace. |
| Benchmark | `benchmarks/`, `datasets/` sintéticos e testes de avaliação | Produz corpus/gold isolado, runner, métricas, baselines e relatório conforme protocolo. Não altera contratos de core sem integrador. |
| Segurança e QA | `tests/security/` e revisão de contratos | Casos de autorização, isolamento, revogação e injeção; encaminha correções ao owner apropriado. |

Possível paralelismo após G0: ingestão, Atlas, ProcessRAG, benchmark e QA usam contratos congelados e fixtures sintéticas explícitas; se uma dependência real ainda não está pronta, usar doubles somente em testes, sem representá-los como pipeline funcional. O integrador conecta os componentes quando seus gates forem atendidos. Evitar alterações simultâneas no mesmo arquivo e não criar diretórios vazios apenas para representar ownership.

### Gates de integração

1. **G0 — Contratos e arquitetura:** schemas e interfaces versionados, semântica de autorização/orçamento/proveniência e ADRs revistos. Entregar fixtures acordadas e comandos locais para testes. Nenhuma implementação paralela deve alterar unilateralmente os contratos.
2. **G1 — Entrada e segurança básica:** documento sintético → chunks e spans verificáveis → candidatos validados, com tenant/ACL e revisão; testes de parse e negação por padrão passam.
3. **G2 — Atlas:** grafo não trivial, relações e aliases com evidência; busca e cada salto respeitam autorização e orçamento, inclusive caminho através de nó restrito.
4. **G3 — ProcessRAG:** reconstrução parcial fundamentada, gaps, conflitos, razão de parada e resultado estruturado; testes de ordem parcial, orçamento e falha segura.
5. **G4 — Integração vertical:** exemplo completo em corpus sintético, sem rede ou credenciais por padrão; cobertura de ausência, conflito, ACL e revogação; indicar claramente extração por double versus extração real com provider opt-in.
6. **G5 — Avaliação:** baseline textual e benchmark reproduzíveis, gold isolado, métricas e relatório auditável; embeddings e avaliação por modelo somente se disponíveis e registrados. Smoke demonstra funcionamento, não superioridade.

Em cada gate: revisão do integrador, testes relevantes efetivamente executados, documentação atualizada e riscos registrados. Um gate bloqueado não autoriza afirmar implementação ou resultado inexistente. Studio, lançamento, serviços distribuídos e conectores reais dependem de decisões e validação posteriores.


## Produtor local experimental de previsões

O comando `python -m nexus.evaluation.local_predictions --corpus corpus.json --queries queries.json --strategy bm25 --limit 5` imprime JSON compatível com o avaliador de IDs existente; a estratégia `atlas` usa expansão lexical de requisitos e preenche vagas com BM25. O corpus contém apenas `{"documents":[{"name":"...","text":"..."}]}`; consultas usam `{"queries":[{"query_id":"...","query":"..."}]}`. O processo não recebe nem abre gold; o isolamento de arquivos e processos é responsabilidade do executor.

A comparação usa IDs dos chunks. Candidatas cuja evidência não cabe inteiramente em um único chunk são omitidas; a estratégia Atlas realiza buscas adicionais e o mesmo limite de resultados não iguala custo computacional. Não mede modelo semântico, condições, conflitos, latência, tokens ou ACL, não é runner completo do EnterpriseBench e não demonstra superioridade. O teste sintético de unidade valida somente o fluxo e compatibilidade com o scorer.
