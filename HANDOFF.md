# Handoff

Mais recente: chat local com LangGraph, SSE real parcial, SQLite e checkpoints, anexos por turno e ramificação; leia ADR 016. Testado com provider simulado, não com modelo real. Nenhuma proteção multiusuário ou ACL está concluída. A prioridade seguinte é autenticação e publicação coordenada, seguidas de ferramentas reais de Atlas/ProcessRAG e testes de revogação de ponta a ponta.

Mais recente: provider OpenRouter e seleção de modelos no Studio, configurados com `OPENROUTER_API_KEY` apenas no ambiente do backend. Ver ADR 015 e README. Sem chamada real validada; testes usam doubles. Não usar dados protegidos ou assumir limite de custo.

Experimento opt-in anterior: IA com Ollama e pipeline sintético em `examples/ollama_semantic_demo.py`; veja ADR 014. Não foi executado modelo real. Embeddings e saídas são apenas para corpus não sensível previamente autorizado; ProcessRAG e publicação coordenada pendentes.

O Studio ativa busca densa/híbrida e resposta com evidências por argumentos de modelo Ollama; ver README. Índice em memória é invalidado nas alterações de corpus; sem prazo total de inferência. A extração por LLM não está no Studio. Suíte integrada: 122 testes offline, com doubles nos testes de IA.

Mais recente: veja ADR 013 e `DEVELOPMENT_STATUS.md`. Existe busca lexical interna pré-filtrada na autoridade em memória, com revalidação e teto de chunks, sem deadline ou divulgação coordenada. Não integrar a clientes, Studio ou dados protegidos. A suíte integrada passou com 97 testes offline.

Atualização de 26/11/2026: a busca local experimental de vizinhos de requisitos parte de até 20 chunks lexicais e segue rótulos exatamente iguais com limites, spans e truncamento; somente corpus pré-autorizado, sem ACL ou validação semântica. Não está exposta no Studio e não é ProcessRAG. Studio compara as duas buscas lexicais com uma execução medida de cada, sem benchmark. Parser limita chunks (padrão 10.000) e falha explicitamente ao exceder. Suíte integrada: 92 testes offline passaram; veja `DEVELOPMENT_STATUS.md`. Permanecem os gates de autorização e divulgação coordenada antes dos adaptadores.

Leia AGENTS.md, context/, FOUNDATION.md, docs/ e a memória operacional. Há tipos e portas iniciais, orçamento cooperativo, revisão documental e parser UTF-8 puro; ainda não existe pipeline integrado. O parser recebe bytes previamente autorizados, sem I/O ou ACL. G0 permanece em andamento: revisar e integrar condições, snapshots, política e armazenamento seguro antes de retrieval; verificar tenant e revogação em cada fronteira.

Estado mais recente: `nexus.process.support.assess_support` verifica disponibilidade estrutural de grupos alternativos sobre IDs já autorizados, sem comprovar suporte ou realizar acesso. Extrator rejeita conservadoramente ponto e vírgula. Política e registro locais têm tetos; exportação offline depende de hard links e não publica o par atomicamente. Consulte `DEVELOPMENT_STATUS.md` para validação e limites atuais. Parágrafos posteriores são históricos; atualizações mais recentes prevalecem.

Verifique os testes antes de alegações; siga TASKS.md e os gates em docs/BENCHMARK.md. Não trate fixtures ou planos como resultados de produção.

Há também um laboratório local efêmero (`nexus.local_lab`, `nexus.studio`) com baseline lexical e demo sintética. Ele não cumpre os contratos de autorização e não deve receber dados sensíveis. Leia o ADR 006 e o quickstart antes de estendê-lo.

O laboratório agora dispõe de BM25 e extração textual limitada de candidatos `REQUIRES` (`nexus.atlas.extraction`) sem grafo, além de avaliador offline (`nexus.evaluation`) que recebe predições e gold separados. Veja ADR 007. Não reivindique extração geral, segurança multiusuário ou benchmark completo. O Studio em execução precisa ser reiniciado para carregar alterações.

Há um snapshot textual imutável em `nexus.storage` e uma política experimental de grants/sessões em `nexus.security`, independentes e ainda não ligados ao laboratório. O host deve autenticar, proteger administração e coordenar revogação com publicação; verificar antes e depois isoladamente não basta. IDs de evidência devem ser resolvidos dentro de tenant/snapshot; nunca tratá-los como globais. `BudgetMeter.check_expansion` foi declarado para corresponder ao medidor existente. Veja ADR 008.

`nexus.storage.authorized.AuthorizedSnapshotReader` agora liga os dois para leitura interna de spans. Ele não consulta classificação atual da fonte: um snapshot histórico pode conter escopo obsoleto. Não exponha ao Studio nem a clientes até implementar autoridade de fonte atual e publicação atômica coordenada; ver ADR 009. Condições/branches permanecem sem contrato implementado; AND/OR de aplicabilidade deve ser distinto de AND/OR do suporte e não implica ordem ou XOR.

Atualização: o leitor agora exige `MemorySourceRegistry` e verifica ambos os escopos, histórico e atual. O registro detecta remoção e reclassificação, mas tem lock separado da política; revalidação não é commit atômico. Não exponha a clientes. Consulte ADR 010 para requisitos de coordenação.

`nexus.security.transactional.MemoryEvidenceAuthority` é um protótipo separado: lock único serializa política, classificação e append de um span verificado em outbox interna. Não conecta ao leitor anterior, não é `AuthorizedPublisher` e não entrega ao destinatário. Não usar a fila como direito irrevogável nem expô-la; uma saída posterior exige coordenação com revogação. Veja ADR 011.

`nexus.atlas.graph.build_candidate_graph` constrói grafo interno a partir de snapshot, sem ACL ou travessia; não exponha nós/arestas ou contagens a clientes. `examples/build_synthetic_atlas.py` demonstra apenas corpus sintético. `nexus.process.conditions` traz schemas declarativos de condições/ramos com AND/OR de aplicabilidade distinto de suporte. Próxima integração exige autorização para cada suporte e endpoint antes de fanout, orçamento e publicação, conforme ADR 012.
