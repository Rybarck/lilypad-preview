# ADR-018 — Visualização do Knowledge Atlas no Studio

Status: accepted for the local Studio slice, 2026-11-30.

## Contexto

O Studio atual não usa o grafo interno de `nexus.atlas`: esse objeto é host-only e não pode ser divulgado. A fonte visual desta fatia é `/api/candidates`, que retorna metadados dos documentos do laboratório local e relações `REQUIRES` candidatas com seus trechos, limitadas a 100. O Studio continua restrito a corpus sintético ou previamente autorizado e não sensível. A API não publica comunidades semânticas, traces por nó, nem expansão autorizada.

Respostas persistidas já contêm atividades reais do runtime (`tool`, `query`, `results`), evidências, lacunas e, no caminho de requisitos, relações candidatas associadas por `evidence_id`. O servidor invalida a metadata de respostas antigas quando as fontes mudam. A tela pode consultar essas respostas, mas deve ignorar metadata stale e turnos com anexos temporários ao sobrepor traces ao mapa do workspace.

## Contratos da interface

- **Entrada do snapshot:** resposta atual de `/api/candidates`; inclui nome, revisão, bytes e quantidade de trechos por documento, além das relações candidatas. Cada aresta preserva `action → prerequisite`, tipo `REQUIRES`, estado candidato e seu documento/trecho. `truncated` permanece visível.
- **Dados de renderização:** documentos são nós `doc:<revision_id>`; entidades usam `entity:<rótulo exato>`. Todos os documentos importados aparecem, mesmo sem candidata. Arestas vêm somente das candidatas retornadas: não há ligações visuais inventadas entre documento e entidade. Componente conectado e grau são derivados do snapshot. Componente não significa departamento ou comunidade semântica; grau significa número de relações candidatas incidentes, não importância normativa.
- **Worker de layout:** recebe listas limitadas de nós/arestas, coordenadas anteriores por rótulo e orçamento explícito de iterações; devolve posições e estado de conclusão. Não cria relações nem descobre comunidades.
- **Replay:** consome `AssistantMessage.metadata` sem enriquecimento: atividades na ordem gravada, contadores, fontes, lacunas, claims e relações candidatas sustentadas por `evidence_id`. Atividade de busca sem visita por nó não pode acender nós. Só arestas com IDs que também estejam nas relações candidatas registradas podem receber destaque.
- **Renderer:** expõe ciclo de vida pequeno (`update`, seleção/câmera, `resize`, `destroy`) para que layout, renderização e estado de interação continuem separados.

## Decisão

Manter o Studio vanilla e desenhar pontos e segmentos por WebGL nativo. Embora Three.js exista no build do mascote, o bundle não exporta seu runtime para o Atlas; reempacotá-lo duplicaria dependência e build. Layout e expansão de foco usam um worker local separado. Não carregar CDN, criar contrato de grafo de backend nem conectar `InternalCandidateGraph`. A primeira entrega inclui Knowledge Universe, Neural Focus e Retrieval Replay sobre os dados e traces existentes.

O Universo mostra documentos e entidades do snapshot limitado. Foco mostra a vizinhança a profundidade configurada no mesmo snapshot. Replay percorre atividades concluídas gravadas e o resultado real da resposta; não anima um percurso ausente do trace. A interface mantém busca, seleção e modos, oferece tema claro e escuro no gráfico, e recolhe as limitações em um aviso expansível. Modo, seleção, filtros, tema e câmera são estado de interface, não dados do motor.

## Avaliação de bibliotecas

| Opção | Adequação observada | Decisão |
|---|---|---|
| Sigma.js | WebGL e eventos para grafos; requer Graphology e integração/lifecycle próprios. Boa opção futura para um GraphStore autorizado maior. | Não adicionar dependências ao Studio vanilla nesta fatia. |
| Graphology | Estrutura de grafo e algoritmos, incluindo componentes; não é renderer por si só. | Sem necessidade no snapshot limitado, onde as operações são diretas. |
| ForceAtlas2 | Algoritmo de layout acoplado ao ecossistema Graphology; pacote consultado se descreve como WIP. | Não usar como base da primeira implementação. |
| Cosmograph | WebGL para grafos/embeddings em escala alta, com workspace/app e modelo de dados mais amplo. | Avaliar novamente depois que houver um GraphStore autorizado e corpus que justifique essa escala. |
| D3 force | Integrador flexível; a documentação recomenda worker para layout estático grande. Renderização/worker ainda precisariam ser conectados ao Studio. | A estratégia de layout será isolada no worker; sem adicionar D3 neste corte. |
| React Force Graph | 2D Canvas e variantes 3D/WebGL; requer React, ausente da aplicação atual. | Não migrar o Studio de framework para uma tela. |
| WebGL nativo | Buffers de pontos e segmentos cabem na tela vanilla atual e não exigem novo bundle ou dependência de runtime. | Escolha para esta fatia; manter fallback Canvas 2D e reavaliar com medições maiores. |
| Three.js | Dependência fixada para o mascote, mas o bundle atual não exporta seu runtime ao Atlas. Reempacotar aumentaria o build visual. | Não reutilizado nesta UI. |
| Renderer WebGL próprio | Usa APIs do navegador e buffers GPU sem React ou Graphology; câmera e hit testing ficam em módulo isolado. | Escolha inicial, com custo de manutenção de shaders, câmera e interações registrado. |

Referências dos autores: [Sigma rendering](https://www.sigmajs.org/concepts/rendering/), [Sigma quickstart](https://www.sigmajs.org/get-started/quickstart/), [Graphology](https://github.com/graphology/graphology), [Graphology ForceAtlas2](https://github.com/w8r/graphology-layout-forceatlas2), [Cosmograph](https://cosmograph.app/docs-app/), [D3 force simulation](https://d3js.org/d3-force/simulation), [React Force Graph](https://github.com/vasturiano/react-force-graph).

## Consequências e limites

- O mapa é uma exploração local de candidatas; ele não representa comunidades validadas, importância organizacional ou política oficial.
- Documentos sem relações permanecem como nós isolados. A lista e o painel mostram nome e metadados básicos; o conteúdo integral não é enviado como parte do snapshot de visualização.
- Retries, progressos e visitas por nó só podem aparecer se estiverem no metadata persistido. O replay existente não cria visitas por nó para `hybrid_search`.
- A UI não fornece ACL, isolamento multiusuário ou publicação coordenada. Não pode ser conectada a fontes protegidas.
- O teto atual de 100 relações limita o mapa real. O benchmark sintético roda 1k/10k/100k no renderer e não demonstra capacidade de retrieval ou do pipeline NEXUS.
- Reavaliar Sigma/Cosmograph e um contrato de snapshot autorizado quando o gate G2 do Atlas for concluído.

## Medição sintética

Execução no Chrome em primeiro plano, pixel ratio 1, grafo determinístico com duas arestas por nó e oito componentes. Uma rodada por escala:

| Nós / arestas | Layout | Preparação e upload | Primeiro desenho com minimapa | Envio de desenho, média / máximo | Frame, média / P95 | Picking P50 / P95 | Buffers GPU estimados |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1.000 / 2.000 | 80,8 ms | 7,3 ms | 27,00 ms | 0,18 / 0,50 ms | 16,67 / 16,80 ms | 0 / 0,10 ms | 261,7 KiB |
| 10.000 / 20.000 | 94,9 ms | 34,8 ms | 6,00 ms | 0,20 / 0,40 ms | 16,90 / 16,80 ms | 0 / 0,10 ms | 2,6 MiB |
| 100.000 / 200.000 | 456,3 ms | 225,6 ms | 36,40 ms | 0,11 / 0,20 ms | 17,78 / 16,80 ms | 0,10 / 0,30 ms | 11,8 MiB |

No overview acima de 20k arestas, o renderer omite linhas até zoom 0,18; acima de 25k nós, oculta rótulos até zoom 0,5. O minimapa amostra até 12k posições em grafos grandes. O LOD manteve o frame observado em cerca de 18 ms nesta rodada. Heap varia com GC; o delta não é memória retida confiável. Os bytes de buffer estimam atributos enviados à GPU, sem incluir grafo, objetos JS ou render target. Houve uma rodada reportada por escala, sem repetição estatística. Resultados não medem ingestão, busca, ACL, suporte semântico ou escala de produção.
