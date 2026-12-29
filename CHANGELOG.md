# Changelog

## 2026-12-01 — Controles e caixa de mensagem

- Controles de fontes e modelo têm tipografia leve, ícone de fontes preto e identificação visual para modelos OpenAI.
- A caixa de mensagem cresce com o conteúdo até uma altura limitada e passa a oferecer rolagem após esse limite.

## 2026-12-01 — Estados do Froggo no chat

- O Froggo mostra “thinking” durante o processamento e a geração, e “working” enquanto atividades de ferramentas estão em andamento.

## 2026-12-01 — Resiliência para respostas fundamentadas

- Consultas sobre arquivos e currículos agora seguem para busca mesmo se o planejador selecionar conversa direta; um plano malformado usa a pergunta original em uma busca limitada.
- A síntese explicita que as citações são rótulos inteiros zero-based; afirmações sem fontes recuperadas válidas são omitidas e registradas como lacuna.
- JSON de síntese inválido resulta em abstenção explícita, em vez de encerrar o turno com erro genérico.
- Testes offline cobrem roteamento, citações inválidas e abstenção; nenhum documento pessoal foi enviado durante a validação.

## 2026-11-30 — Sign in with ChatGPT no Studio

- Adicionado fluxo local SIWC com PKCE, validação de ID token, sessões cifradas, refresh rotativo, troca de contas, catálogo oficial e inferência Responses API em streaming.
- Adicionada seleção de provedor, aviso de uso da assinatura, ligação às configurações de uso, consentimento para teste real e busca lexical quando não há provider de embeddings.
- Testes automatizados usam doubles; OAuth e inferência reais ainda exigem verificação manual com uma conta elegível.
- Limitações, instalação e procedimento manual em `docs/chatgpt-sign-in.md`.

## 2026-11-26 — Studio conversacional experimental

- Chat local com histórico e checkpoints SQLite, LangGraph, eventos de atividade, streaming direto e citações navegáveis.
- Anexos por turno, invalidação conservadora de histórico derivado e ramificações não destrutivas para editar/regenerar.
- Resumos progressivos limitados e ferramenta de requisitos candidatos conectada à busca híbrida; não são evidência validada nem ProcessRAG.
- Suíte integrada: 185 testes offline passaram com LangGraph/checkpoints isolados e providers simulados; um teste pulado.
- Testes com graph e banco reais usam provider simulado; sem inferência real ou autorização multiusuário.

## 2026-11-26 — OpenRouter experimental

- Provider de chat e embeddings, catálogos separados e seleção no Studio; chave carregada no ambiente do backend.
- Testes usam respostas simuladas; sem execução real por ausência de chave.
- Suíte integrada: 132 testes offline passaram; sintaxe JavaScript verificada.

## 2026-11-26 — Experimento de IA opt-in

- Adaptador Ollama, extração estruturada com spans, índice vetorial/híbrido e geração de claims com referências verificadas.
- Exemplo sintético de ponta a ponta e integração opcional ao Studio para busca e resposta.
- 122 testes offline passaram com doubles nos testes de IA; modelo real e benchmark não executados.

## 2026-11-26 — Busca interna pré-filtrada

- Busca lexical interna filtra tenant e escopos antes do parsing e ranking e invalida resultados após alteração da política; sem divulgação coordenada.
- Reduzidas estruturas mantidas pela busca lexical do laboratório; sem medição de desempenho.
- Suíte integrada: 97 testes offline passaram.

## 2026-11-26 — Exploração local e limites de ingestão

- Expansão experimental limitada de candidatos de requisitos a partir de sementes lexicais, preservando evidências; sem ACL ou validação semântica.
- Comparação exploratória no Studio entre as duas buscas lexicais sobre a mesma consulta e corpus; não é benchmark.
- Limite configurável de chunks na ingestão UTF-8, com falha explícita ao exceder.
- Suíte integrada: 92 testes offline passaram; sintaxe JavaScript e exemplo de Atlas sintético verificados.

## 2026-11-25 — Robustez de suporte e componentes locais

- Corrigida perda de contexto de ponto e vírgula no extrator conservador de candidatos.
- Adicionada avaliação limitada da presença de evidências em grupos conjuntos e alternativos, sem validação semântica ou autorização.
- Limitados grants, sessões e fontes em componentes experimentais em memória.
- Relatórios offline preparados antes de publicação exclusiva; dependem de hard links e o par não é atômico.
- Suíte integrada: 87 testes offline passaram; o exemplo de Atlas sintético foi executado.

## 2026-11-25 — Construção interna inicial do Atlas

- Builder de grafo candidato a partir de texto e spans reais de snapshot; exemplo sintético reproduzível.
- Schemas declarativos experimentais para condições, grupos AND/OR e ramificações, com referências estruturais verificadas.

## 2026-11-25 — Commit interno experimental

- Autoridade em memória serializa grants, classificação e registro de um span verificado em fila interna limitada. Não implementa entrega ou publicação autorizada.
- Ajustado teste do servidor para aceitar encerramento ou reset de conexão no Windows.

## 2026-11-25 — Classificação atual de fontes

- Registro em memória por tenant/documento e leitura interna conservadora com verificação de escopos histórico e atual.
- Testes de remoção, reclassificação e alteração revertida durante leitura; publicação transacional permanece pendente.

## 2026-11-25 — Leitura interna de spans

- Leitor liga snapshot à política em memória e verifica acesso e integridade antes de retornar um trecho ao host; sem publicação coordenada ou classificação atual da fonte.
- Testes cobrem tenant, revogação, integridade e erro genérico de acesso.

## 2026-11-25 — Fundação de snapshot e política

- Snapshot textual imutável limitado com hash do manifesto e validação de tenant/revisões.
- Política experimental em memória com grants explícitos, sessões emitidas por host e invalidação por alteração de política; sem autenticação ou publicação atômica.
- `BudgetMeter` declara `check_expansion`, já implementado pelo medidor cumulativo.

## 2026-11-25 — Candidatos e avaliação offline

- Extração limitada de candidatos `REQUIRES` com spans; Studio apresenta a origem e a condição não validada.
- BM25 por trecho como segunda baseline lexical; avaliador offline de IDs com exportação JSON/CSV.
- Prazo absoluto para conexões lentas no Studio e correção de limite de JSON escapado; serviço continua local e sem ACL.

## 2026-11-25 — Laboratório local experimental

- Interface loopback para demo sintética, importação temporária UTF-8 e inspeção de busca lexical sobre trechos reais.
- Quickstart sem serviços externos; testes de busca, limites e fluxo HTTP. Sem ACL, Atlas, ProcessRAG ou benchmark executável.

## 2026-11-25 — Fundação em desenvolvimento

- Adicionado medidor de orçamento e testes offline; contratos existentes permanecem provisórios.
- Criada memória operacional do desenvolvimento. Não há motor end-to-end nem benchmark executado.


## 2026-11-25 — Revisões e ingestão textual

- Adicionados contrato de revisão, verificação de texto/spans e parser UTF-8 determinístico em memória.
- Bundle rejeita IDs duplicados e gaps apontando para obrigações inexistentes.
- Suíte integrada: 36 testes offline passaram. Autorização e retrieval continuam pendentes.
