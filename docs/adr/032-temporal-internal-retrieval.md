# ADR 032 — Vigência em recuperação interna

Status: experimental, 03/12/2026.

Quando `as_of` é fornecido em UTC, o motor usa o intervalo de cada revisão
`[effective_from, effective_to)` antes da fragmentação, pontuação, formação do
grafo e varredura de divergências. Uma data anterior ao início conhecido ou
igual/posterior ao fim conhecido exclui a revisão. Se a data não está fora dos
limites conhecidos mas algum deles falta, a vigência é desconhecida: a fonte
permanece candidata e o bundle relata a lacuna quando sua evidência é usada.
Sem `as_of`, nenhuma data atual é presumida e não há filtragem temporal.

O snapshot contém apenas uma revisão por documento. Logo, esta consulta não
seleciona automaticamente versões históricas ausentes e o bundle informa essa
limitação. O intervalo não comprova autenticidade, autoridade, aplicabilidade
ou suporte semântico. Fontes são filtradas pela política atual mesmo em
consultas históricas. A implementação permanece host-only, com revalidação,
sem publicação coordenada com revogação. Prioridade de autoridade e
equivalência semântica continuam sem implementação.
