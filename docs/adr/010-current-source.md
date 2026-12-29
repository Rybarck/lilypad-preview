# ADR-010 — Classificação atual de fontes

Status: experimental; 2026-11-25.

O host confiável mantém um registro em memória com escopo atual por tenant e documento. Ausência e remoção negam acesso; somente registro explícito reativa uma fonte. A revisão global monotônica muda em mutações efetivas e detecta mudanças revertidas, conservadoramente inclusive em outras fontes.

O leitor de snapshot exige esse registro e grants tanto para o escopo histórico quanto para o atual. A interseção evita ampliar automaticamente acesso a revisões antigas quando uma fonte se torna pública. Ele reconsulta o estado após verificar o span e rejeita mudanças durante a leitura. O contrato do construtor foi alterado para exigir explicitamente o registro; não há fallback ao escopo histórico.

O registro e a política têm locks distintos e não coordenam o retorno ou divulgação. Mudanças após a última checagem ainda podem ocorrer. Não são autenticação, persistência nem fronteira multiprocesso; não expor o leitor ao Studio ou a clientes. A futura publicação precisa de uma autoridade transacional comum para política, classificação e commit ao destinatário, sem streaming prévio nem callbacks arbitrários. Testar corridas e falhas de commit antes de alegar segurança para dados protegidos.
