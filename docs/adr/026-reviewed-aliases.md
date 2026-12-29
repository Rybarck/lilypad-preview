# ADR 026 — Aliases revisados na navegação interna

Status: experimental, 2026-12-01.

Um registro imutável em memória aceita decisões explícitas de revisão de alias vinculadas a tenant e snapshot, com identificador de revisor e span pertencente ao snapshot. Verifica hash, offsets e a presença literal dos dois nomes no trecho. Isso não comprova equivalência semântica nem autentica o revisor: o host confiável deve autenticar e autorizar a decisão. Chaves usam igualdade textual exata; recusas ou aprovações contraditórias não produzem resolução automática.

A navegação interna opcional pode agrupar nós por uma aprovação do mesmo snapshot filtrado, sem alterar os nós ou arestas originais e sem criar novas relações. Expansão retorna spans das revisões em grupos visitados. Uma decisão ambígua não cria agrupamento; não há fechamento transitivo de aliases. A autoridade interna aceita decisões apenas depois de filtrar o snapshot; spans fora do conjunto filtrado são recusados. O módulo não integra o Studio nem uma autoridade de entrega e não é um GraphStore autorizado. Revogação, histórico persistente e interface de revisão permanecem pendentes. Nunca expor a registry ou a expansão a cliente sem aplicar as políticas atuais e a publicação coordenada.

A autoridade interna aceita revisões após filtrar as fontes; teste específico confirmou recusa de evidência em fonte restrita. O resultado permanece host-only e a sessão não autentica o revisor.
