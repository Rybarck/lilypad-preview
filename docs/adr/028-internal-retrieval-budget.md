# ADR 028 — Orçamento cooperativo na busca e expansão internas

Status: experimental, 2026-12-02.

A autoridade host-only aceita opcionalmente um mesmo CumulativeBudget para busca lexical e expansão. A busca cobra uma iteração por chamada autorizada e um candidato por chunk autorizado antes da pontuação. A expansão cobra uma iteração por grupo visitado e um candidato por aresta selecionada; confere profundidade e fanout antes de expandir. A autorização de fontes é aplicada antes de parsing, ranking e construção do grafo. Esgotamento ou prazo levantam BudgetExhausted sem retornar resultado parcial. Uma sessão inválida não consome o orçamento da busca.

O prazo é verificado cooperativamente antes/depois da construção do grafo e entre documentos/chunks e grupos/arestas. Ele não interrompe uma chamada de parsing ou extração em andamento, e max_candidates da travessia não limita a construção prévia do grafo: os limites próprios de documentos, sentenças e relações continuam necessários. Tokens e custo de modelo não são cobrados por esses métodos. O orçamento é opcional para preservar o contrato anterior; os tetos locais existentes continuam ativos.

Estas operações permanecem restritas ao host confiável. O resultado interno não é entrega autorizada; autenticação, isolamento de processos, revogação coordenada com transporte e ACL no Studio continuam pendentes. Os testes não comprovam segurança de produção.
