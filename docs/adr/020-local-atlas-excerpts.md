# ADR 020 — Trechos rastreáveis no mapa local

- Status: Aceito para o laboratório local experimental
- Data: 2026-12-01

## Contexto e decisão

A visualização só criava entidades a partir do extrator textual restrito de requisitos, deixando documentos isolados quando não encontrava frases compatíveis. O endpoint local `POST /api/atlas` retorna os mesmos candidatos de `/api/candidates` e até oito trechos não vazios de cada documento, com spans originais, além de `fragments_truncated`. O limite é aplicado por documento, até 160 trechos. A interface mostra vínculos de pertencimento entre documentos e trechos, e vínculos de evidência entre trecho e entidade candidata quando o span da relação está contido no trecho. Esses vínculos não significam dependência entre documentos nem implicam similaridade semântica.

O mapa usa o renderer e worker locais já existentes, com busca, zoom, foco e inspeção, em vez de adicionar uma dependência de visualização nesta etapa. O Obsidian serve de referência para navegação visual; Cytoscape.js e Sigma.js são opções MIT para futura substituição, se a interação e o desempenho exigirem. Referências: [Graph view do Obsidian](https://obsidian.md/help/Plugins/Graph%2Bview), [Cytoscape.js](https://js.cytoscape.org/), [Sigma.js](https://www.sigmajs.org/).

## Limites

O mapa usa os primeiros trechos de cada documento e sinaliza quando foram omitidos outros. Trechos podem não coincidir com tópicos, e relações candidatas continuam dependentes da gramática restrita do extrator. Caminhos direcionados usam apenas relações candidatas de requisito, não ligações de pertencimento. O endpoint e a visualização pertencem ao laboratório local sem ACL ou publicação autorizada. Anexos temporários por turno não são adicionados ao corpus do mapa. O trabalho não prova capacidade de recuperação ou escala.

Atualização: até 100 conexões não direcionadas entre documentos são candidatas de navegação criadas quando seus textos compartilham ao menos duas palavras distintas de cinco ou mais caracteres após uma lista limitada de palavras comuns. São coincidências lexicais, não relações semânticas validadas ou dependências. A inspeção apresenta as palavras e trechos reais de ambas as fontes; cada trecho ilustra pelo menos uma das palavras, e as demais podem aparecer em outras partes do documento. As conexões usam todos os trechos, inclusive aqueles não exibidos como nós, e não entram na busca de caminhos de requisitos. O usuário pode ocultar todos os rótulos no mapa.

Atualização posterior: a visão inicial é limitada aos documentos e a referências internas explícitas `[[arquivo]]` e `[texto](arquivo.md)` resolvidas por nome de arquivo inequívoco. Referências externas, ausentes, ambíguas e para o mesmo arquivo são descartadas; o trecho de origem acompanha o vínculo. A resolução é limitada aos nomes de arquivos importados e não reproduz toda a semântica de um vault Obsidian. A seleção de trechos e de sugestões lexicais é opt-in; recomendações lexicais continuam identificadas como candidatas. Documentos sem links continuam visíveis. As forças e o destaque de vizinhos são implementados localmente, inspirados na [documentação da visualização de grafo do Obsidian](https://obsidian.md/help/plugins/graph) e de [links internos](https://obsidian.md/help/links); isso não faz o NEXUS operar como um vault.
