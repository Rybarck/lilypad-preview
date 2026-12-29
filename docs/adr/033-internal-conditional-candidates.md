# ADR 033 — Candidatas condicionais no bundle interno

Status: experimental, 03/12/2026.

O bundle pode carregar `conditional_candidates`, uma tupla de candidatas
literais de guarda ou alternativa. Um marcador `se`, `caso`, `exceto se` ou
`salvo se` acompanha texto de guarda e um pré-requisito; uma alternativa sem
guarda preserva dois pré-requisitos em OR não exclusivo. Cada candidata tem
ID, ação e ID de evidência presente no bundle. Não são predicados executáveis,
afirmações validadas ou relações incondicionais. Quando há candidatas, a
montagem interna produz `schema_version` 1.1; bundles anteriores continuam
válidos com a lista vazia e versão 1.0. Consumidores de JSON devem aceitar o
campo adicional e interpretar explicitamente a versão 1.1.

A autoridade valida as sementes e seus grants atuais e históricos antes de
ler as fontes, aplica `as_of`, analisa até 20 revisões das sementes e retorna
somente candidatas cujos spans se sobrepõem às evidências selecionadas. Usa o
orçamento cumulativo, limita sentenças e candidatas, informa truncamento e
descarta a etapa interrompida. Sessões revogadas invalidam o resultado.
Parsing e extração individuais não são interrompíveis. A gramática é estreita,
e a ausência de candidatas não comprova ausência de condições. As evidências
não validam semanticamente as regras, nem sua autoridade ou aplicabilidade.
O bundle permanece host-only e não autoriza entrega coordenada.
