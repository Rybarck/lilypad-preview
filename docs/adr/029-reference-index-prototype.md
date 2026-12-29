# ADR 029 — Protótipo de índice de referências explícitas

- Status: experimental, integrado ao laboratório local do Studio
- Data: 2026-12-02

O módulo `nexus.atlas.reference_index` mantém unidades identificadas pelo
chamador, referências com offsets, contagens de links resolvidos e pendentes e
backlinks. Inclusões, atualizações e exclusões reavaliam as origens afetadas
por nomes e aliases alterados. Nomes ambíguos permanecem pendentes. A navegação
local é bidirecional, limitada por profundidade e quantidade de nós.

O índice é independente da visualização e aceita apenas um corpus previamente
autorizado. Não implementa ACL, tenant nem publicação coordenada. Não deve ser
exposto a dados protegidos. O laboratório mantém IDs lógicos no corpus local;
registros anteriores recebem IDs reproduzíveis e são gravados no formato novo
na próxima alteração do corpus. O índice é recriado ao carregar o corpus e
atualizado por inclusão durante a construção do laboratório. O Studio atual
reconstrói o laboratório em alterações, não há atualizações persistentes parciais.
O parser suporta um subconjunto de Markdown, wikilinks e listas simples de
aliases no frontmatter. Referências explícitas `./` e `../` são resolvidas em
relação ao documento de origem, sem aceitar saída acima da raiz lógica, e links
apenas para seções são autorreferências. Nomes ambíguos permanecem pendentes.

O Atlas visual usa referências explícitas e não cria relações por coincidência
de palavras ou por categoria. O renderer WebGL e a física locais existentes
foram mantidos; a inicialização já não fixa centros por componentes. O endpoint
mantém o limite de 20 documentos e 100 referências exibidas, sinalizando
truncamento. Destinos pendentes aparecem como nós com filtro próprio. Faltam
uma fronteira de autorização e testes de escala integrados. O protótipo não representa uma
implementação completa do Obsidian.

Referências: [Graph view](https://help.obsidian.md/plugins/graph),
[unresolvedLinks](https://docs.obsidian.md/Reference/TypeScript%20API/MetadataCache/unresolvedLinks).
