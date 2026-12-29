# ADR-003 — Proveniência e processos sob incerteza

Status: aceito para contratos, com implementação pendente; 2026-11-25.

Decisão: fonte, revisão de conteúdo e texto extraído têm identidades e hashes distintos; spans usam índices Unicode no texto extraído imutável e intervalo [início,fim), sem normalização posterior. Validar recorte e referência antes da publicação. Candidatos, observações, inferências e decisões humanas são distintos. Suporte pode ser um OR de grupos, cada grupo um AND de spans; uma prova alternativa só é usada quando todos os seus itens são autorizados, e sem revelar outras provas. Citação válida é condição necessária, não prova de suporte semântico.

`REQUIRES` representa ação → pré-requisito; `PRECEDES` representa anterior → posterior. Não derivar ordem total por topological sort nem inferir precedência automática de dependência. Preservar condições e alternativas declarativas, sem executar predicados. Classificar ciclos sustentados como possíveis loops e os demais como conflitantes ou não resolvidos; não apagar silenciosamente. Vigência, autoridade, exceção e conflito permanecem explícitos.

Consequências: interfaces são mais ricas e rederivações exigem mais processamento. Sem resolução segura de aliases, manter entidades separadas e ambiguidade; nunca fazer merge entre tenants. Modelo mínimo não afirma suportar toda semântica BPMN/Petri. Abordagem só é útil quando os produtores comprovarem spans e as consultas mantiverem ACL.
