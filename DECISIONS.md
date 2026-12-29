# Decisões técnicas

As decisões vigentes e suas justificativas estão nos ADRs em `docs/adr/`. O core permanece independente de LLM e serviços. Orçamentos devem ser cumulativos e usar relógio monotônico; segurança, credenciais e coordenação de revogação não são garantidas por tipos ou pelo medidor de orçamento. Nenhum novo serviço ou dependência de runtime foi introduzido nesta etapa.


Revisões documentais carregam hash do texto UTF-8 exato, tenant e referência de escopo; a referência não autoriza acesso. Spans usam offsets Unicode [início,fim). O parser preserva BOM e CRLF e recebe bytes já autorizados.

O ADR 006 registra o laboratório local lexical efêmero e sua separação explícita das futuras fronteiras autorizadas do motor.

O ADR 007 registra extração conservadora de candidatos, BM25 e pontuação offline de evidências, sem modificar contratos do core.
