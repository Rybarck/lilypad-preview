# ADR-011 — Commit interno de evidência

Status: protótipo experimental; 2026-11-25.

Uma autoridade em memória possui grants, classificação atual e sessões vinculadas a um destinatário informado pelo host. Um único lock serializa alterações de política/classificação e o commit de um span validado a uma outbox interna limitada. São exigidos grants para os escopos histórico e atual; qualquer mudança efetiva invalida sessões. Testes exercitam revogação antes e depois do commit e concorrência controlada.

O commit é exclusivamente uma inserção interna, não uma divulgação ao destinatário nem implementação de `AuthorizedPublisher`. A outbox contém texto e está acessível somente ao host confiável. Uma entrega futura deve verificar todos os suportes e coordenar a saída com a mesma autoridade de revogação, sem streaming prévio ou callback arbitrário; uma fila pendente não cria direito de entrega após revogação. Persistência, autenticação, múltiplos spans e garantias entre processos estão pendentes. Não usar com dados protegidos nem integrar ao Studio nesta fase.
