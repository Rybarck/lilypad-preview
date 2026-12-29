# Estado do desenvolvimento

## Revisor literal integrado — 03/12/2026

`LiteralRequirementReviewer` implementa baseline sem rede que confirma apenas
um requisito simples literalmente idêntico a todos os trechos e se abstém em
outros casos. Em três cenários sintéticos confirmou um literal e se absteve em
paráfrase e contradição. Não avalia contexto geral nem estabelece confiabilidade
semântica. A avaliação foi um teste pequeno, não independente. Ver ADR 036.

Validação offline: 327 testes executados, 15 ignorados por dependências
opcionais, sem falhas. Publicação de rede e autenticação permanecem pendentes.

## Entrega local e avaliação de revisões — 03/12/2026

Uma capacidade do destinatário em processo recebe bundle e evidências no mesmo
lock que serializa revogação; sessão vinculada, tenant, snapshot, grants atuais
e históricos e integridade são validados antes do commit. Isso requer host
confiável e autenticação externa e não é publicação pela rede ou isolamento entre
processos. Um avaliador calcula matriz de confusão e estados não revisados a
partir de decisões e gold separados; nenhum revisor real foi avaliado. Ver ADR 036.

Validação offline: 324 testes executados, 15 ignorados por dependências
opcionais, sem falhas. Testes de concorrência cobrem entrega e revogação.

## Interface de revisão semântica interna — 03/12/2026

Adicionada revisão opt-in de obrigações por revisor fornecido pelo host, com
spans verificados, reautorização, limites e checagem de referências. A decisão
do revisor fica em relatório separado e não altera o status da obrigação.
Não há revisor real ou autenticado, avaliação de qualidade ou entrega
protegida; o caminho continua host-only. Ver ADR 035.

Validação offline: 318 testes executados, 15 ignorados por dependências
opcionais, sem falhas. Os testes de revisão usam apenas revisores simulados.

## Buscas por obrigações e comparação offline — 03/12/2026

O host pode fornecer até dez obrigações para buscas direcionadas sob os mesmos
filtros e orçamento cumulativo. Evidências candidatas são vinculadas às
obrigações, que permanecem desconhecidas até validação semântica. Um comparador
avalia previsões salvas de múltiplas estratégias contra o mesmo gold, sem
executar retrieval e sem comprovar isolamento do gold. Ver ADR 034.

Validação offline: 314 testes executados, 15 ignorados por dependências
opcionais, sem falhas. O exemplo sintético executou duas buscas direcionadas.
Publicação coordenada, validação semântica e benchmark isolado continuam abertos.

## Condições e alternativas no bundle interno — 03/12/2026

O bundle interno inclui candidatas literais de guarda, exceção e alternativa
com evidência rastreável, sem convertê-las em relações incondicionais. O campo
adicional usa versão 1.1 quando preenchido; a gramática é restrita e a saída
permanece host-only. Ver ADR 033. A etapa filtra autorização e vigência,
compartilha orçamento e descarta resultados após revogação.

Validação offline: 309 testes executados, 15 ignorados por dependências
opcionais, sem falhas. Sem validação semântica ou entrega protegida.

## Vigência na recuperação interna — 03/12/2026

Consultas `as_of` em UTC excluem fontes comprovadamente fora de seu intervalo
antes da busca, grafo e varredura de divergências. Fontes com limites ausentes
continuam candidatas, e o bundle informa vigência desconhecida quando usadas.
Sem `as_of`, não há filtragem temporal. O snapshot ainda contém no máximo uma
revisão por documento; autoridade e equivalência semântica seguem pendentes.
O caminho permanece host-only. Ver ADR 032.

Validação offline: 304 testes executados, 15 ignorados por dependências
opcionais, sem falhas. Os testes incluem extremos do intervalo, limites
desconhecidos, conflito expirado e fonte restrita.

## Divergências literais no bundle interno — 03/12/2026

A autoridade filtra fontes antes da detecção limitada de declarações opostas;
pares relevantes retornam com ambos os spans como conflitos candidatos no
bundle interno. A varredura compartilha o orçamento, informa truncamento e
descarta resultados em alteração de política. Não resolve vigência, escopo
ou semântica e não autoriza publicação. Ver ADR 031.

Validação offline: 300 testes executados, 15 ignorados por dependências
opcionais, sem falhas. Sem validação de modelo real ou entrega protegida.

## Bundle procedural interno — 03/12/2026

`retrieve_internal_bundle` converte a exploração filtrada em `EvidenceBundle`
com relações candidatas e spans, lacunas e trace. O agrupamento de rótulos é
exploratório, não comprova processo ou passos; `as_of` é rejeitado. A saída é
restrita ao host e não autoriza entrega. O exemplo sintético
`examples/internal_procedural_bundle.py` foi executado, retornando duas relações
e evidências de TI e RH, sem a fonte restrita. Ver ADR 031.

Validação offline: 297 testes executados, 15 ignorados por dependências
opcionais, sem falhas. Não houve modelo real ou validação de entrega segura.
Obrigações, condições, conflitos e publicação coordenada continuam pendentes.

## Composição procedural interna — 03/12/2026

`explore_internal` combina busca filtrada e expansão candidata com orçamento
compartilhado; em exaustão preserva apenas a busca concluída e revalida a
sessão. É host-only, sem publicação coordenada ou garantia de segurança para
clientes, e não constitui ProcessRAG completo. Ver ADR 031. O carregamento
repetido da mesma demonstração preserva identidades e histórico do Studio.

Validação offline: 293 testes executados, 15 ignorados por dependências opcionais,
sem falhas na segunda execução. A primeira execução teve um erro intermitente
de conexão abortada em teste HTTP; o teste isolado e a repetição passaram. Não
houve teste de modelo real ou validação de segurança de produção nesta etapa.

## Orçamento da recuperação interna — 02/12/2026

Busca e expansão internas podem compartilhar CumulativeBudget. A busca cobra chunks autorizados e a expansão cobra grupos/arestas, conferindo prazo, saltos e fanout; esgotamento descarta a operação. Parsing e extração síncronos não são interrompíveis, e o limite de candidatos da travessia não restringe a construção inicial do grafo. O orçamento é opcional; ver ADR 028. Isso não integra autorização ao Studio nem coordena entrega com revogação.

Validação offline com dependências opcionais: 284 testes executados, um ignorado, sem falhas. Nenhuma chamada a modelo real foi feita nesta etapa.


## Validação real e ambiguidade de condição — 01/12/2026

Em uma execução HTTP sintética com gpt-6.2-sol, o modelo atribuiu um sujeito implícito à condição “Se aprovado”, embora a frase não o especificasse. O prompt passou a exigir a preservação literal ou declaração da ambiguidade; em uma nova execução o modelo manteve “Se aprovado” e relatou a lacuna. Isso não garante suporte semântico em outros casos. A segunda execução reportou 208/41 tokens de entrada/saída para planejamento e 380/186 para resposta, total 588/227; o provider não informou custo monetário. Duração 9,689 s. Não há avaliação estatística.

A consulta ao keychain foi possível no contexto autorizado fora do sandbox; a sessão NEXUS estava ativa e autorizada, sem modelo selecionado. Os testes escolheram modelo temporariamente e não alteraram a preferência persistida. A confirmação anterior de chave ausente era específica do contexto restrito de execução, não prova de sessão desconectada.


## Integração e medições adicionais — 01/12/2026

- Teste real opt-in com ChatGPT gpt-6.2-sol, corpus integralmente sintético e LangGraph: a execução direta completou em 9,844 s; a execução HTTP em base temporária completou em 9,112 s, com busca lexical, expansão, condição e conflito. O resultado HTTP registrou as três fontes esperadas, duas afirmações com referências e lacunas; a geração reportou 362 tokens de entrada e 177 de saída. Os números de tokens são somente a última chamada, não o custo total. Uma execução não valida qualidade geral. A seleção de modelo foi temporária e não modificou a preferência do usuário. Scripts opt-in em tools/verify_chatgpt_synthetic.py e tools/verify_chatgpt_http_synthetic.py.
- Instalação temporária das versões opcionais fixadas permitiu rodar LangGraph. Corrigido erro no status HTTP quando o host injeta provider sem nome; teste de alteração de corpus agora faz alteração real. Um teste HTTP adicional confirma que anexo temporário não é expandido no Atlas. Suíte: 278 testes, 1 ignorado (caso de dependência ausente), sem falhas.
- Aliases revisados são limitados ao snapshot filtrado e sua evidência é retornada em expansão interna; fonte restrita não pode fornecer uma revisão. A autenticação do revisor, interface, persistência e entrega autorizada continuam pendentes (ADR 026).
- O renderer separa e inspeciona relações paralelas; testes manuais e limitações estão no ADR 027. Physics usa Barnes–Hut e grade de colisão, ainda no thread principal e até 1.000 nós. Fixações sobrevivem a atualização do grafo, não a reload. O benchmark CPU sintético mediu cerca de 10 ms de média em 1.000 nós após otimização, sem renderização e com uma única rodada.

Pendente para concluir as seis frentes: autenticação, isolamento multiusuário/tenant e política antes de toda busca e expansão, entrega coordenada com revogação, revisão humana autenticada e persistente, semântica abrangente de condições/exceções/conflitos e versões, benchmark independente com gold isolado e múltiplos cenários/modelos/custos, física em worker e interatividade/desempenho em grafos maiores. O Studio ainda é apenas local, sem fronteira de segurança para dados protegidos.


## Avanços integrados e limites — 01/12/2026

- A extração experimental preserva guardas, exceções e alternativas de gramática estreita, sem converter candidatos em dependências incondicionais. Uma varredura literal limitada detecta possíveis divergências afirmativas/negativas entre revisões e preserva ambos os spans; o agente prioriza os dois lados juntos no contexto. Não resolve condições, suporte semântico, autoridade ou vigência (ADRs 023 e 025).
- A autoridade interna valida e registra lotes de evidência atomicamente sob o lock de política; não é entrega autorizada. Autenticação, isolamento multiprocessos e revogação coordenada na publicação continuam abertos (ADR 024).
- O renderer WebGL separa arestas paralelas por curvas, usa cores por tipo e traceja sugestões; clique abre a relação no inspetor para até 2.000 arestas. Acima de 20.000 arestas as curvas voltam a segmentos retos por LOD. O painel permite tamanho, opacidade, tema claro e indica seleção/fixação; física interativa fica desativada acima de 1.000 nós. Teste no Chrome selecionou três arestas sintéticas diferentes e uma relação do corpus demonstrativo, além de testar tema e fixação.
- Uma execução sintética de renderer no Chrome visível mediu 1.000 nós/2.000 arestas: frame médio 39,44 ms, P95 50 ms, preparação 19,1 ms; 10.000/20.000: frame médio 48,08 ms, P95 200 ms, preparação 131,7 ms. Uma rodada por escala; mede renderer/layout estático, não física interativa, retrieval ou escala de produção. Resultados variam com carga do host e não atendem à expectativa de movimento fluido nesta medição.
- O smoke de recuperação com três consultas foi executado; dados e limitações em examples/benchmark_smoke/README.md. Não é estudo de qualidade ou benchmark estatístico.
- Validação: 271 testes executados, 13 ignorados por dependências opcionais. Verificação real com ChatGPT pendente: o armazenamento seguro do NEXUS informou ausência da chave de criptografia do sistema; não foram expostos tokens nem iniciada inferência.


## Produtor de previsões sintéticas — 01/12/2026

Adicionado `nexus.evaluation.local_predictions`: gera previsões por BM25 ou expansão candidata, limitadas ao mesmo número de chunks e compatíveis com o avaliador de IDs. O processo não recebe gold. O teste sintético verifica determinismo, limites, ausência de resultados e compatibilidade com o scorer; não substitui isolamento externo, benchmark completo ou comparação estatística. A expansão usa trabalho adicional e omite spans que não cabem em um único chunk. Ver docs/BENCHMARK.md.


## Candidatas condicionais — 01/12/2026

Implementada extração local conservadora de guarda inicial, exceção inicial e alternativas textuais, com spans verificados e limites. Candidatas de fontes selecionadas podem entrar no contexto do agente sem virar arestas incondicionais; o prompt solicita preservar a condição. Ver ADR 023 para gramática e limites. Não há validação semântica, detecção de conflitos, avaliação de guardas ou reconstrução completa de processos.

Validação: 259 testes unitários executados, 13 ignorados por dependências opcionais; node --check passou para chat.js e atlas.js. O endpoint Ollama em 127.0.0.1:11434 não estava disponível e a consulta ao armazenamento seguro da sessão ChatGPT do NEXUS retornou CredentialStoreError. Nenhum modelo real foi chamado.


## Trace das buscas procedurais — 01/12/2026

O resultado procedural passa a registrar separadamente o número efetivo de trechos BM25, sementes lexicais e candidatos expandidos. O agente inclui as duas buscas internas no histórico persistido e o Studio nomeia essas etapas no chat e no replay. Os eventos internos são apresentados após a conclusão da ferramenta; não há eventos de progresso em tempo real para essas buscas, nem IDs de fontes ou visitas por nó que elas não tenham registrado. As sementes adicionais oriundas da busca inicial não são contadas como sementes lexicais. O contrato anterior de candidatos permanece compatível com chamadas que não fornecem trace.

Validação: `PYTHONPATH=src python -m unittest discover -s tests/unit`: 254 testes executados, 13 ignorados por dependências opcionais. `node --check` passou para chat.js e atlas.js. Sem teste visual nesta alteração, sem execução de modelo real e sem LangGraph nos testes ignorados. Este avanço não conclui os gates de segurança, reconstrução de processos, benchmark ou física/multiplex.


## Integração procedural local no agente — 01/12/2026

A ferramenta experimental de requisitos do workspace usa `explore_local_requirements`, preservando até 20 spans verificados da busca inicial como sementes adicionais. Ela converte as candidatas verificadas para o contrato existente do agente e propaga as lacunas de cobertura, conflito/condição/ordem não avaliados e limites para a resposta. O adaptador também executa uma baseline BM25 local limitada, além da busca inicial e da busca lexical de sementes; esse custo ainda não foi medido. O trace conversacional atual resume a exploração como atividade de requisitos; não detalha a baseline interna. Anexos temporários continuam forçando busca no índice do turno sem expansão no Atlas do workspace.

Validação offline: `PYTHONPATH=src python -m unittest discover -s tests/unit`: 254 testes executados, 13 ignorados por dependências opcionais, inclusive testes com LangGraph. Testes exercitam sementes verificadas, expansão sintética, propagação de lacunas, ausência e truncamento; não verificam a conversa completa com LangGraph ou modelo real. Não constitui ProcessRAG completo nem autorização para dados protegidos.

Pendente: autenticação e ACL antes de ranking/expansão, divulgação coordenada com revogação, reconstrução de condições/alternativas e conflitos com fontes, orçamento cumulativo, avaliação com modelo real e benchmark independente, integração e testes end-to-end com LangGraph, trace detalhado de todas as buscas e controle de custo. O Atlas visual interativo permanece parcial, incluindo multiplex e validação de desempenho.


## Resultado procedural local — 01/12/2026

A API Python experimental `nexus.process.local_retrieval.explore_local_requirements` reúne baseline BM25, expansão textual limitada, requisitos candidatos com fontes verificadas, lacunas e eventos efetivamente executados. A exploração usa até 20 sementes lexicais por sua API existente; a baseline utiliza seu próprio limite. A saída é sempre parcial ou não encontrada, não declara política ou ordenação e não verifica conflitos, condições ou completude. Não é EvidenceBundle nem ProcessRAG autorizado; use somente corpus integralmente pré-autorizado e não sensível. O exemplo `examples/local_procedural_retrieval.py` usa dados sintéticos.

Validação: 42 testes executados, 6 ignorados por ausência de LangGraph, com `PYTHONPATH=src python -m unittest tests.unit.test_local_procedural_retrieval tests.unit.test_conversation_tools tests.unit.test_local_lab tests.unit.test_conversation_agent`. O exemplo executou com sucesso usando Python do runtime local. Não houve modelo real, teste de ACL ou avaliação de qualidade.


## Contexto procedural do agente — 01/12/2026

A composição experimental do contexto deduplica evidências por ID antes de aplicar o limite de três fontes candidatas e reserva espaço para a busca híbrida. Quando um candidato recuperado fica fora das fontes enviadas ao modelo, a resposta informa essa limitação; relações distintas com a mesma evidência permanecem disponíveis na visualização, desde que o trecho esteja no contexto. A rota de anexos continua forçando busca no índice do turno, pois os anexos não integram o Atlas do workspace. Não há alteração de ACL, execução de processos ou validação semântica.

Validação offline: `PYTHONPATH=src python -m unittest tests.unit.test_conversation_agent tests.unit.test_conversation_tools tests.unit.test_local_lab tests.unit.test_ai_pipeline`: 44 testes executados, 6 ignorados por ausência de LangGraph. Inclui expansão de candidatos em documentos sintéticos e respostas simuladas; não é teste com modelo real, benchmark ou ProcessRAG completo.


## Mapa local de documentos e trechos — 01/12/2026

A visão padrão mostra documentos e referências internas explícitas resolvidas por nome inequívoco; trechos e conexões lexicais candidatas são opcionais. Destinos desconhecidos, externos ou ambíguos não são ligados. A extração depende do texto importado conservar a sintaxe do link; não replica integralmente a resolução do Obsidian. O hover destaca a vizinhança no renderer WebGL. Ver ADR 020.

O mapa também mostra até 100 conexões candidatas entre documentos por palavras exatas compartilhadas, com trechos de evidência em ambas as fontes; não são relações semânticas validadas. Rótulos de trechos aparecem somente em foco ou hover, e o controle Rótulos permite ocultar todo o texto do grafo. Consulte o ADR 020 para critérios e limites.

O endpoint local `/api/atlas` acrescenta até oito trechos reais por documento ao mapa, com spans e indicação de truncamento. Documentos são ligados aos próprios trechos; entidades candidatas são ligadas ao trecho de suporte quando há contenção de spans, e relações de requisitos permanecem identificadas como candidatas. O mapa ajusta o enquadramento, evidencia os nomes das fontes e permite selecionar trechos e inspecionar sua origem. O layout é local e não cria relações sem suporte. Anexos temporários não fazem parte do mapa. A extração continua restrita e o laboratório não é uma fronteira de autorização. Ver ADR 020.

## Busca com ChatGPT e embeddings separados — 01/12/2026

A inicialização e a ativação do OpenRouter somente registram esse provider para embeddings quando há um modelo de embeddings selecionado. Ao iniciar com OpenRouter sem modelos e depois selecionar ChatGPT, o Studio usa busca lexical em vez de chamar o OpenRouter incompleto. Testes offline incluem esse cenário; a chamada real segue pendente de confirmação pelo usuário.

A busca conversacional usa o mesmo provider de embeddings que construiu o índice, inclusive quando o ChatGPT é o provider de geração. Anexos usam busca lexical quando não há embeddings separados. A validação offline cobriu anexos e consultas simuladas; a integração real com ChatGPT ainda precisa ser verificada. A tentativa com os diretórios opcionais isolados falhou porque `langgraph.graph` não está acessível no runtime de teste.

## Resiliência da resposta fundamentada — 01/12/2026

O planejador de conversas força busca para pedidos sobre documentos, arquivos, anexos e currículos, e usa a pergunta original em busca limitada se seu JSON estiver malformado. A síntese agora pede rótulos de fonte zero-based; claims com referências ausentes, repetidas ou fora dos resultados são omitidos e expostos como lacuna. Respostas estruturadas inválidas resultam em abstenção explícita, sem mostrar texto não validado. Testes offline de pipeline, roteamento, anexos, integração e HTTP passaram com providers simulados; testes que exigem LangGraph foram pulados porque a dependência opcional não está disponível neste runtime. Nenhuma chamada real ao ChatGPT foi feita.

## Sign in with ChatGPT — 30/11/2026

O Studio agora oferece o fluxo SIWC oficial em Python: registro dinâmico, PKCE/state/nonce, callback loopback, verificação de ID token, persistência cifrada com chave no keychain do SO, refresh rotativo, contas separadas, revogação, catálogo de modelos e Responses API em streaming com JSON Schema. Identidade e permissão `chatgpt.tokens.use.direct` são estados separados. Há seleção de provider, indicador de uso do plano, link oficial de uso, consentimento para teste real e fallback lexical quando não há embeddings; não há fallback automático para outro provider. Mensagens, anexos e trechos recuperados podem ser enviados à OpenAI. Usar apenas conteúdo autorizado e não sensível.

Não foi executada autenticação ou inferência ao vivo. A integração cobre geração no Studio, mas não adiciona overrides por operação, chamadas de ferramentas, adaptador async LangChain/LangGraph, totais de uso da assinatura ou suporte Docker para callback local; operações futuras do Atlas/ProcessRAG/EnterpriseBench ainda dependem dos pipelines correspondentes. Ver [guia SIWC](docs/chatgpt-sign-in.md) e [ADR 019](docs/adr/019-chatgpt-subscription-inference.md).

Validação desta alteração: 13 testes SIWC, 14 testes do Studio, 16 testes dos providers Ollama/OpenRouter e 24 testes de extração/pipeline/retrieval/agente passaram em Python 3.12.14; 6 casos de agente foram pulados porque LangGraph não está acessível. `compileall` e `node --check src/nexus/studio/chat.js` passaram. A suíte pytest completa não foi executada: `pytest` não está instalado. A tentativa de rodar `test_conversation_http` não foi conclusiva porque o runtime não conseguiu ler os artefatos opcionais isolados em `.dev-deps-langgraph`.

## Exclusão individual de fontes — 30/11/2026

O Studio e o laboratório permitem excluir individualmente documentos do corpus local. A operação verifica revisão e impressão do corpus apresentado, persiste o novo conjunto junto da geração, invalida o índice semântico e torna respostas anteriores indisponíveis. A revisão dos documentos restantes pode mudar ao reconstruir o corpus. O arquivo original no computador não é apagado; históricos, checkpoints, backups e páginas livres do SQLite podem reter texto. Não é revogação coordenada nem apagamento forense.

## Importação de arquivos — 30/11/2026

Fontes e anexos temporários aceitam PDF, DOCX, TXT, MD, CSV e TSV. A extração local usa `pypdf` e `python-docx` opcionais; aplica limites de tamanho, páginas e expansão de DOCX. PDFs sem camada de texto exigem OCR, não implementado; DOCX extrai parágrafos e tabelas do corpo, sem garantir imagens, cabeçalhos ou formatação. Apenas texto extraído é persistido; offsets e hashes referem-se a esse texto, sem mapeamento para páginas nem hash do arquivo original. Não há isolamento de processo ou deadline total para parsers de arquivos não confiáveis; use somente fontes autorizadas e não sensíveis.

## Inteligência visual do Atlas — 30/11/2026

O Studio oferece Knowledge Universe, Neural Focus e Retrieval Replay sobre `/api/candidates` e metadata persistida. O snapshot visual usa igualdade textual exata; cor identifica componente conectado, e tamanho reflete relações incidentes. Filtros, busca, lista virtualizada, foco de vizinhança, seleção e caminho dirigido preservam as candidatas existentes; não criam relações. Seleção mostra documento, trecho e span. A captura continua limitada a 1.000 sentenças e 100 relações, com truncamento explícito; nós isolados, comunidades semânticas e expansão autorizada não existem na API. Replay exibe atividades, fontes, lacunas e relações candidatas presentes em metadata não stale; não inventa visitas por nó e não incorpora turnos com anexos temporários. O Studio não implementa ACL ou revogação coordenada e deve usar somente dados sintéticos ou previamente autorizados e não sensíveis.

O renderer usa WebGL nativo com fallback Canvas 2D e layout em worker. Em snapshots com mais de 20.000 arestas, o overview oculta arestas até zoom 0,18; com mais de 25.000 nós, também reduz rótulos até zoom 0,5. Seleção/foco volta a mostrar rótulos; o minimapa amostra até 12.000 posições em grafos grandes. Esse LOD é da interface; não aumenta o limite do endpoint.

Benchmark do renderer no Chrome em primeiro plano, pixel ratio 1, com grafo determinístico sintético (2 arestas por nó, 8 componentes), 30/11/2026:

| Nós / arestas | Layout no worker | Preparação e upload | Primeiro desenho com minimapa | Envio de desenho, média / máximo | Intervalo de frame, média / P95 | Picking P50 / P95 | Buffers GPU estimados |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1.000 / 2.000 | 80,8 ms · 16 passagens | 7,3 ms | 27,00 ms | 0,18 / 0,50 ms | 16,67 / 16,80 ms | 0 / 0,10 ms | 261,7 KiB |
| 10.000 / 20.000 | 94,9 ms · 8 passagens | 34,8 ms | 6,00 ms | 0,20 / 0,40 ms | 16,90 / 16,80 ms | 0 / 0,10 ms | 2,6 MiB |
| 100.000 / 200.000 | 456,3 ms · 1 passagem | 225,6 ms | 36,40 ms | 0,11 / 0,20 ms | 17,78 / 16,80 ms | 0,10 / 0,30 ms | 11,8 MiB |

Foi uma execução reportada por escala, sem repetição estatística. Layout, primeiro desenho e heap variam com carga/GC; o heap delta não é memória retida confiável. O buffer estimado cobre atributos GPU, não objetos do grafo ou memória total. O teste usa dados sintéticos e não mede retrieval, ingestão, autorização, qualidade nem escala de produção. O endpoint real continua limitado a 100 relações.

Para reproduzir a página, sirva a raiz do repositório em loopback com `python -m http.server 18766 --bind 127.0.0.1` e abra `http://127.0.0.1:18766/tools/frog-build/atlas-benchmark.html`.

## Expansão interna do Atlas — 30/11/2026

`MemoryEvidenceAuthority.expand_atlas_internal` filtra revisões por escopos histórico e atual antes de construir um grafo candidato efêmero e percorrê-lo em largura, nas duas direções, por rótulos exatos e sementes múltiplas. Arestas preservam direção e spans; limites e truncamento são explícitos. Alteração de política durante o cálculo invalida a sessão e descarta o resultado. O ID do grafo pertence ao snapshot filtrado. Ver ADR 017.

O resultado permanece restrito ao host confiável: não existe entrega coordenada com revogação, autenticação, proteção multiprocessos ou autorização de uso posterior. Não há aliases, comunidades, fallback, deadline cumulativo ou validação semântica. O Atlas autorizado e os gates do roadmap continuam pendentes; o recurso não está ligado ao Studio ou a dados protegidos.

Validação: `PYTHONPATH=src` e `python -m unittest discover -s tests/unit`, usando o Python do runtime local: 197 testes executados, 13 ignorados por dependências opcionais ausentes. Os testes cobrem filtragem anterior à construção, ponte restrita, ciclos, limites, múltiplas sementes, reclassificação, invalidação de sessão e mudança de política durante o cálculo. Não é avaliação de segurança de produção nem benchmark.

## Studio conversacional — implementação parcial, 26/11/2026

O chat é a página inicial; o laboratório permanece em `/lab`. Conversas, títulos e turnos são persistidos em SQLite, com ramificação não destrutiva para editar/regenerar. LangGraph seleciona conversa direta, busca híbrida ou exploração limitada de requisitos candidatos seguida de busca híbrida, e usa checkpoint SQLite com namespace por conversa e geração de workspace. Respostas com evidências são validadas estruturalmente e apresentadas com fontes clicáveis; a geração direta transmite deltas reais. Atividades da busca são eventos reais; cancelamento é cooperativo. Anexos temporários são recuperados no turno sem alterar a base. A troca de fontes invalida e oculta respostas derivadas antigas, mas dados persistidos não são cifrados. Ver ADR 016.

Validação integrada: 185 testes offline passaram com LangGraph 1.2.24 e checkpoint SQLite 3.1.3 isolados, desserialização estrita e providers simulados; um teste exclusivo para ausência de LangGraph foi pulado por a dependência estar presente. Sem execução com modelo real, isso não mede qualidade ou segurança de produção.

O fluxo foi exercitado por HTTP com LangGraph, índice semântico e SQLite reais e provider simulado, incluindo duas mensagens, anexos, streaming, interrupção e exclusão de checkpoints. Históricos longos recebem resumos progressivos estruturados vinculados à geração do workspace; são memória não verificada, não evidência. Não há credencial nem modelo local disponível neste ambiente: nenhuma conversa com modelo real foi validada. Persistência local não é autenticação, ACL, isolamento entre usuários, revogação coordenada ou proteção de dados sensíveis. Continuam pendentes ferramentas reais/autorizadas de Atlas e processos, múltiplos workspaces seguros e avaliação de qualidade; o objetivo completo segue em andamento.

O chat também apresenta sugestões derivadas das fontes atuais e uma visualização interativa limitada de relações candidatas, conectada aos trechos efetivamente recuperados. Não infere ordem nem valida política e não substitui os exploradores de Atlas ou ProcessRAG autorizados.

A expansão candidata agora aceita também spans verificados obtidos pela busca híbrida como sementes. Um teste sintético com embeddings simulados recuperou uma dependência fora do top-k inicial; isso demonstra o caminho de execução, não superioridade nem qualidade semântica de modelo real.

## Configuração OpenRouter pelo painel — 30/11/2026

O seletor junto ao campo de mensagem abre o painel de controle de provider e modelos. A chave pode ser digitada ali, validada pelo backend com a carga dos catálogos e mantida somente na memória do processo até seu encerramento; não é devolvida ao navegador nem salva em disco. Modelos de chat e embeddings podem ser selecionados independentemente, e a troca de chave ou modelos invalida o índice semântico. O modo CLI com `OPENROUTER_API_KEY` continua disponível. A instância local não autentica usuários separados: uma chave configurada pela interface vale para a instância inteira. A conexão real depende de acesso externo; nenhuma credencial real foi usada nesta alteração.

O chat agora distingue falhas HTTP comuns do OpenRouter e problemas de formato de resposta sem mostrar corpo de erro, texto consultado ou credencial. HTTP 429 aparece como limite temporário; 401/403 como chave recusada; 402 como crédito/limite da conta; 400/404/422 como modelo ou parâmetros recusados. A falha original não foi reproduzida, portanto o motivo exato ainda precisa ser identificado após reiniciar o servidor com esta alteração.

## OpenRouter — 26/11/2026

Provider experimental com chave `OPENROUTER_API_KEY` carregada no backend, catálogos de chat e embeddings, seleção independente, embeddings e chat com schema. O Studio pode ser iniciado sem modelos, carregar os catálogos e selecionar ambos; mudar modelos invalida o índice. Conteúdos e consultas são enviados externamente e podem ter custo. A chave não é exibida no navegador. A integração não fornece ACL nem orçamento cumulativo; ver ADR 015. Testes usam respostas simuladas e, sem chave disponível, nenhuma inferência real foi executada.

Validação integrada: 132 testes offline passaram em Python 3.12.14 com `PYTHONPATH=src` e `python -m unittest discover -s tests/unit`; `node --check src/nexus/studio/app.js` passou. A inicialização sem variável de chave retornou erro explícito. Dois testes de conexão em Windows foram ajustados para aceitar encerramento abortado/reset após o prazo; a suíte final passou.

## Integração de IA experimental — 26/11/2026

Existe agora adaptador Ollama HTTP loopback com modelos separados de chat e embeddings, extração estruturada de entidades/relações com citações literais validadas, índice vetorial em memória e busca híbrida BM25 + cosseno por RRF, além de geração com referências restritas aos trechos recuperados. `examples/ollama_semantic_demo.py` conecta ingestão sintética, extração, indexação e resposta. Os testes de integração usam provider simulado; a porta padrão Ollama estava fechada e nenhum modelo real foi executado. Citação válida não prova suporte semântico. Ver ADR 014.

O Studio pode ativar Ollama via argumentos do servidor para consultas vetoriais/híbridas e respostas citadas; o índice é invalidado ao alterar fontes. O corpo HTTP mantém prazo de leitura, mas a inferência tem apenas timeout de socket por operação, sem deadline total. Testes do Studio usam provider simulado. A extração estruturada por IA está disponível no exemplo Python, não no Studio.

Validação integrada: 122 testes offline passaram com Python 3.12.14 e `PYTHONPATH=src`, usando `python -m unittest discover -s tests/unit`; `node --check src/nexus/studio/app.js` passou. Não foi feito benchmark ou validação de modelo real.

É um experimento exclusivamente opt-in para corpus não sensível e previamente autorizado. Não integra a autoridade experimental, nem oferece ACL, revogação, entrega coordenada, orçamento cumulativo ou proteção completa contra prompt injection. Não constitui Atlas autorizado, ProcessRAG ou agente LangGraph; outros provedores, semantic chunking, reranking, cache/persistência e avaliação comparativa continuam pendentes. O servidor Ollama local pode encaminhar chamadas externamente e sua configuração deve ser verificada.

## Busca interna pré-filtrada — 26/11/2026

`MemoryEvidenceAuthority.search_internal` filtra tenant e grants histórico/atual antes de fragmentar e ranquear documentos, por sobreposição lexical. Sessão e snapshot são verificados; uma mudança efetiva de política durante o cálculo invalida a sessão e descarta o resultado. O teto é de 10.000 chunks por consulta, além dos limites de snapshot. Não há deadline cooperativo ou publicação coordenada: o resultado é somente para host confiável e não pode ser exposto ao Studio nem usado para dados protegidos. Ver ADR 013.

A busca lexical do laboratório passou a guardar somente contagens dos termos da consulta em trechos correspondentes e selecionar top-k sem ordenar todos os candidatos; BM25 continua usando estatísticas de todos os trechos do corpus previamente autorizado. Não houve medição de desempenho.

Validação desta etapa: 97 testes offline passaram com Python 3.12.14 e `PYTHONPATH=src` usando `python -m unittest discover -s tests/unit`; `node --check src/nexus/studio/app.js` passou. Os testes incluem filtragem antes do parser, escopos histórico e atual, tenant/sessão/snapshot, alteração revertida durante cálculo e teto de chunks. Não comprovam segurança de produção.

## Etapa integrada — 26/11/2026

`LocalLab.search_requirement_neighbors` usa até 20 trechos lexicais como sementes e percorre candidatos `REQUIRES` em ambas as direções quando rótulos são exatamente iguais. Preserva spans, evita ciclos e informa limites e truncamento. A API é experimental, somente Python e restrita a corpus integralmente pré-autorizado; igualdade textual não valida identidade ou suporte. Não é Atlas autorizado nem ProcessRAG.

O Studio compara sobreposição lexical e BM25 na mesma consulta, corpus e limite, apresentando evidências e tempos medidos de uma execução por estratégia. É exploração local, sem gold, repetição estatística ou ACL, não um benchmark. O parser UTF-8 agora limita a 10.000 chunks por padrão e falha sem resultado parcial quando excedido; o chamador pode ajustar o limite.

Validação: 92 testes offline passaram com `PYTHONPATH=src` e `python -m unittest discover -s tests/unit`; `node --check src/nexus/studio/app.js` passou. `examples/build_synthetic_atlas.py` retornou um candidato sintético, 10 sentenças e sem truncamento. Não foi realizada avaliação de qualidade, escala ou segurança de produção. Próximo gate: leitura e expansão com filtro anterior a ranking e fanout e divulgação coordenada com revogação; depois integrar ProcessRAG e adaptadores LangChain/LangGraph.

Milestone 01 permanece em andamento. Estão implementados tipos e portas iniciais, orçamento cooperativo, metadados de revisão de documento, verificação de hashes/spans e parser puro de UTF-8 com chunking. O parser recebe bytes já obtidos e autorizados pelo chamador: não acessa arquivos nem implementa autenticação ou ACL.

O laboratório local experimental possui corpus efêmero de até 20 documentos, demo sintética, importação UTF-8, buscas por sobreposição lexical e BM25 por trecho, extração limitada de candidatos `REQUIRES` e interface para inspeção de spans. A busca opera somente sobre corpus pré-autorizado e não implementa os contratos de autorização nem o orçamento cumulativo do motor. O servidor aceita apenas loopback e protege operações web com host/origem/token; um prazo absoluto limita conexões lentas, mas não constitui fronteira entre usuários ou processos locais.

Um avaliador offline independente calcula métricas de IDs de evidência a partir de predições e gold separados e exporta JSON/CSV; não executa o retrieval nem comprova isolamento do produtor. G0 ainda não está concluído: existem schemas de condições e snapshot experimental, mas faltam autorização efetiva, armazenamento integrado e revisão dos contratos. Há um grafo candidato interno de gramática estreita, sem travessia autorizada. Não há Atlas navegável, ProcessRAG, integração agêntica ou benchmark executável. A fatia vertical procedural e os critérios finais de aceite permanecem pendentes. Siga TASKS.md e docs/BENCHMARK.md.

## Etapa atual — 25/11/2026

O extrator descarta unidades contendo ponto e vírgula e a continuação imediata após uma linha encerrada por esse sinal, evitando tratar alguns contextos condicionais como requisitos incondicionais. Ainda pode perder contexto em outras fronteiras; continua sendo extração candidata, não validação semântica.

`nexus.process.support.assess_support` avalia presença de IDs já autorizados: todos os IDs de um grupo são necessários e grupos são alternativas. Distingue suporte não declarado, incompleto e completo, com limites explícitos. Presença não prova autenticidade, suporte semântico ou autorização; a função não consulta fontes, não executa condições e não constitui ProcessRAG.

Política e registro de fontes em memória possuem tetos para grants, sessões e fontes. Não há expiração ou liberação individual de sessão: uma alteração efetiva de política invalida sessões e libera capacidade. O avaliador prepara relatórios antes de publicá-los por hard links exclusivos; requer suporte dos sistemas de arquivos, e uma falha entre as duas publicações pode deixar o primeiro relatório completo. Não há transação para o par.

Validação desta etapa: 87 testes offline passaram em Python 3.12.14 com `PYTHONPATH=src` e `python -m unittest discover -s tests/unit -v`. O exemplo `python examples/build_synthetic_atlas.py` retornou um candidato com fonte sintética, 10 sentenças examinadas e sem truncamento. Isso não é benchmark nem validação de qualidade ou segurança de produção.

Dependências seguintes: porta de leitura que filtre antes de estatísticas/top-k e em cada expansão, com autoridade atual e divulgação coordenada; então reconstrução procedural e integração vertical. Adaptadores LangChain/LangGraph e o Studio para corpus protegido dependem desses gates. Arquivos de implementação desta etapa: `src/nexus/atlas/extraction.py`, `src/nexus/process/support.py`, `src/nexus/security/{memory,sources}.py`, `src/nexus/evaluation/evidence.py` e respectivos testes unitários.

Validação em 25/11/2026: 53 testes offline passaram com Python 3.12.14 (`python -m unittest discover -s tests/unit -v`, `PYTHONPATH=src`); sintaxe do JavaScript verificada com `node --check`. Em navegador local, a demo retornou um candidato com citação e a consulta `conta corporativa` em BM25 retornou três trechos. Isso valida o fluxo de demonstração, não mede qualidade, escala ou segurança de produção.

Etapa seguinte: há agora um snapshot textual imutável e limitado para um tenant e uma política experimental em memória com grants explícitos e sessões vinculadas à instância. Ambos são blocos isolados, ainda não integrados ao Studio, à busca ou à publicação. A política não autentica nem coordena a publicação com revogação; snapshots expõem conteúdo ao detentor. O contrato `BudgetMeter` agora declara a checagem de expansão já disponível no medidor. Suíte integrada: 59 testes offline passaram em Python 3.12.14. Não usar esses blocos como prova de segurança de dados protegidos.

Foi integrado um leitor interno de spans de snapshot à política em memória. Ele verifica sessão, tenant e grant antes de materializar, valida integridade e revalida antes de retornar ao host confiável. Revisão ausente e acesso negado retornam erro genérico. O escopo usado vem do snapshot e pode estar desatualizado após reclassificação ou exclusão da fonte; a checagem não é publicação atômica. Não está ligado ao Studio ou à busca e não é adequado para dados protegidos. A suíte integrada passou com 64 testes offline em Python 3.12.14.

Atualização: o leitor interno agora exige também um registro experimental de classificação atual por tenant/documento. Fontes ausentes ou removidas são negadas; ambos os escopos, histórico e atual, precisam de grant. Uma revisão monotônica detecta mudanças durante a leitura, inclusive mudanças revertidas. Não há coordenação atômica entre registro, política e divulgação: permanece inadequado para publicação externa ou dados protegidos. Foram executados 70 testes offline em Python 3.12.14, todos passando.

Existe agora um protótipo separado `MemoryEvidenceAuthority`: um único lock serializa grants, classificação e commit de um span verificado numa outbox interna limitada. A sessão é vinculada a destinatário indicado pelo host e mudanças invalidam sessões. Não é implementação de `AuthorizedPublisher`: gravar na outbox não é entregar, e não há autenticação, entrega coordenada, persistência ou proteção multiprocesso. Não integrado ao Studio ou ao retrieval. A suíte completa passou com 73 testes offline; um teste de conexão foi ajustado para aceitar o reset legítimo do Windows, após falhar na primeira execução.

Iniciada a construção do Atlas: `build_candidate_graph` deriva um grafo interno de textos de um snapshot, com nós por texto exato e arestas candidatas `REQUIRES` com spans verificados; limita sentenças/relações e informa truncamento. Não há travessia, deadline, ACL ou publicação e o artefato não pode ser exposto a clientes. O exemplo `examples/build_synthetic_atlas.py` foi executado sobre a demo sintética e retornou um candidato sustentado por trecho. Schemas isolados de condições e ramos verificam referências estruturais, sem execução nem validação semântica. Suíte integrada: 78 testes offline passaram com Python 3.12.14. O Atlas completo e ProcessRAG continuam pendentes.

## Fontes locais persistentes — 30/11/2026

O corpus do Studio é salvo em SQLite no mesmo banco local das conversas, sem criptografia. Reinícios e recargas idênticas preservam a geração; alterações efetivas atualizam o corpus e a geração na mesma transação, e importações inválidas não alteram o workspace. As fontes efêmeras anteriores à atualização não podem ser migradas automaticamente. O recurso é local, para um único host confiável e dados não sensíveis; não é ACL, revogação coordenada, isolamento multiprocessos ou armazenamento protegido. A suíte offline executou 192 testes com 13 ignorados por dependências opcionais ausentes.

## Atlas com documentos independentes — 30/11/2026

O snapshot visual agora inclui metadados dos documentos atuais e desenha todos como nós, inclusive os sem relações extraídas. Nós de documento e de entidade usam IDs distintos; arestas continuam vindo exclusivamente das candidatas `REQUIRES`, sem ligações fabricadas. O painel foi simplificado com estilo claro alinhado ao chat, busca, modos Universo/Foco/Replay e detalhes por seleção. Arquivos sintéticos de currículo, processo com candidatas e nota sem relações estão em `examples/atlas_visualization/`. A visualização segue experimental, local e sem ACL.


### Studio — conexão ChatGPT
O diálogo de conexão do chat apresenta opções Free e planos pagos: Free usa Codex Browser (legacy), enquanto planos pagos usam a autenticação ChatGPT existente. A disponibilidade depende da conta e da autorização retornada. Após uma conexão autorizada, o primeiro modelo retornado é selecionado automaticamente quando ainda não há seleção. O seletor compacto no compositor permite trocar entre os modelos retornados. Busca continua lexical quando não há provedor de embeddings configurado. Não há validação de acesso real a modelos nesta alteração.
