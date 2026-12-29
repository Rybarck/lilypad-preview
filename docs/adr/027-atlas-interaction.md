# ADR 027 — Interação e medição do Atlas local

Status: experimental, 2026-12-01.

O renderer WebGL separa arestas de um mesmo par com curvas amostradas, cores por tipo e traço segmentado para sugestões lexicais; clique inspeciona a evidência para até 2.000 arestas. Acima de 20.000 arestas, o desenho usa segmentos retos por LOD; não garante separação multiplex nessa escala. O mesmo comportamento de curva existe no fallback Canvas. As relações e seus spans originais não são alterados.

No modo universo, cada ligação recebe uma curva suave que se ajusta à distância e à posição dos nós. Até 2.000 arestas, fios ondulam suavemente e recebem um impulso visual amortecido quando os nós se movem; a seleção acompanha o desenho. A animação pausa com movimento reduzido ou em segundo plano. Acima desse limite, mantêm-se curvas estáticas até o LOD de 20.000 arestas. O modo constelação mantém a geometria anterior. A animação é visual e não altera as relações.

A barra do gráfico controla tema claro/escuro; o painel controla tamanho de nó, opacidade de relação e os parâmetros físicos anteriores. A fixação é mantida durante reconstruções do grafo para IDs que continuam visíveis; não persiste ao recarregar a página e é limpa no reset. A repulsão interativa usa quadtree com aproximação Barnes–Hut (theta 0,7); colisões usam grade espacial. Casos degenerados podem custar mais; a física continua no thread principal e fica desativada acima de 1.000 nós. Componentes conectados não são comunidades semânticas.

Testes no Chrome com dados sintéticos verificaram as três relações paralelas selecionáveis individualmente, a inspeção de relação no Studio, tema claro, fixação e preservação ao ativar trechos, e arraste após a otimização. Um benchmark Node sintético, dez quadros medidos por escala e sem desenho, mediu antes/depois aproximadamente 51/10 ms de média para 1.000 nós; são execuções únicas, sensíveis a host/JIT, sem inferência estatística ou garantia de FPS no navegador. O benchmark de renderer separado observou frames lentos no host; o cálculo de física ainda não foi movido para worker. Não são medições de retrieval, segurança ou escala de produção.
