# ADR-006 — Laboratório local efêmero

Status: aceito para experimentação inicial; 2026-11-25.

O motor procedural e a autorização ainda não existem, mas é útil testar parsing e recuperação sobre fontes reais desde já. Criamos um serviço local mínimo sem dependências de runtime, com corpus limitado em memória, demo sintética declarada e busca por sobreposição de termos. O Studio chama esse serviço e apresenta spans verificáveis e duração medida. Não há LLM, grafo ou benchmark implícito.

O servidor escuta apenas loopback e verifica host, origem e token para operações; estes controles reduzem exposição por páginas web, mas não autenticam usuários nem defendem contra processos locais. O corpus deve ser não sensível e desaparece ao parar o servidor. As portas de segurança e orçamento do motor não são implementadas por esse laboratório: não usar seu resultado como prova de conformidade, nem promover este serviço diretamente para rede ou produção.

Alternativas: aguardar a conclusão do motor retardaria a validação do parser e da experiência de uso; fingir Atlas ou resultados de benchmark violaria a rastreabilidade. Os exploradores, persistência, provedores e benchmark dependem dos gates registrados no roadmap. A decisão não altera o requisito de engine independente de frontend e autorização prévia a toda recuperação e expansão.
