# ADR 023 — Candidatas condicionais no laboratório local

Status: experimental, 2026-12-01.

O extrator determinístico reconhece uma gramática restrita de requisitos com guarda inicial (se/caso), exceção inicial (exceto se/salvo se) ou duas alternativas ligadas por ou. Cada candidata preserva a frase integral e seu span verificado; alternativas não são consideradas exclusivas. O texto da condição permanece inerte e não é avaliado. Orações ambíguas, negação complexa, condições combinadas e ponto e vírgula são rejeitados conservadoramente. Não há inferência de ordem ou validação semântica.

A exploração local examina apenas documentos de trechos BM25 selecionados ou sementes verificadas; apresenta candidatas sobrepostas a esses spans, com limites explícitos. Elas são encaminhadas ao modelo como texto de fonte separado das arestas REQUIRES incondicionais, sujeitas ao mesmo orçamento de contexto. O sistema solicita que a geração preserve condições, mas verificar uma citação não comprova suporte semântico. A ausência de candidata não prova ausência de condição ou exceção. Conflitos, ramos completos e resolução por autoridade/vigência continuam pendentes.

Não altera contratos de autorização ou publicação: a ferramenta funciona somente sobre corpus integralmente pré-autorizado e não sensível. O trace informa número de candidatas de uma etapa executada, sem alegar um caminho de grafo.
