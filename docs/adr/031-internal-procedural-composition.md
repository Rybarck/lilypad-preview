# ADR 031 — Composição procedural interna com orçamento compartilhado

Status: experimental, 03/12/2026.

`nexus.process.internal_retrieval.explore_internal` combina a busca lexical
pré-filtrada e a expansão do Atlas interno da autoridade em memória. A busca
seleciona trechos; o extrator restrito deriva até 20 rótulos candidatos desses
trechos como sementes para a expansão, preservando as arestas e seus spans.
Busca e expansão usam o mesmo `CumulativeBudget`. Em exaustão, a fase
interrompida é descartada, mas uma busca concluída pode ser retornada como
resultado parcial, após revalidar a sessão. Limites de busca, sementes e grafo
são relatados como possíveis lacunas.

O resultado é somente para o host confiável: a revalidação não coordena entrega
com revogação, não autentica o usuário e não constitui `EvidenceBundle` nem
publicação protegida. A extração de sementes pode perder contexto nas fronteiras
de chunks; igualdade textual não valida identidade ou suporte semântico.
Construção do grafo e parsing continuam não interrompíveis; tokens e custo de
modelo não são contabilizados. A rotina não resolve cobertura, condições,
conflitos, vigência ou ordenação. Não conectar a clientes ou dados protegidos.

## Bundle interno — 03/12/2026

`retrieve_internal_bundle` monta `EvidenceBundle` a partir da exploração acima.
Um agrupamento por consulta apresenta os rótulos como passos candidatos e
as relações `REQUIRES` com seus spans, sem afirmar que o agrupamento seja um
processo real ou que os rótulos tenham sido validados como passos. A saída é
sempre parcial ou não encontrada, contém lacunas e contagens internas e é
revalidada antes de retornar ao host. A consulta `as_of` recebeu filtragem
temporal conservadora no ADR 032. `examples/internal_procedural_bundle.py`
exercita o caminho com corpus sintético e fonte restrita.

O bundle é uma representação de dados, não implementação de `AuthorizedPublisher`
ou autorização de entrega. Nenhum resultado deve ser exposto a clientes antes
de coordenar a divulgação com a autoridade e a revogação; citações verificadas
não provam suporte semântico. Obrigações, resolução de conflitos e reconstrução
de condições permanecem pendentes neste caminho.

## Divergências literais — 03/12/2026

A autoridade interna filtra escopos atual e histórico antes de analisar até
20 revisões e compara declarações literais opostas. Só retorna pares que tocam
um trecho da busca ou uma evidência da expansão; ambos os spans entram no
bundle como divergência candidata. A varredura consome uma iteração e um
candidato por documento analisado do mesmo orçamento, informa truncamento e
revalida a sessão. Seu teto de 20 revisões e o teto próprio do extrator podem
omitir divergências; parsing e detecção não são interrompíveis. Escopo,
autoridade e vigência não são resolvidos, nem equivalência semântica detectada.
Não há autorização de publicação ou garantia de entrega coordenada.
