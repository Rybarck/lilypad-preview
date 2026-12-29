# ADR-004 — Retrieval limitado e hipóteses empíricas

Status: aceito como desenho experimental; implementação pendente; 2026-11-25.

Decisão: seeds autorizadas de busca lexical e vetor opcional; Atlas com múltiplas rotas e fallback global autorizado; ProcessRAG com obrigações descobertas, expansão tipada, busca por lacunas e seleção de evidências sob orçamento acumulado. Um único deadline monotônico e limites de custo atravessam todas as fases. Inicializar resposta parcial antes do loop; parada por suficiência local, estagnação, falha, deadline ou orçamento.

Autorização, vigência e conflitos são filtros/regras separados de pontuação; nunca features de score para permitir acesso. `sufficient` descreve apenas obrigações identificadas, não completude real. Sem processo, retornar resultado genérico autorizado. Garantias de optimalidade para seleção gulosa não se aplicam sem premissas matemáticas verificadas, em particular quando evidências são complementares.

Alternativas: busca somente vetorial é baseline necessária, não solução assumidamente inferior; recuperação global sem Atlas e grafo genérico são comparadores. A combinação proposta é hipótese sujeita a falha, ver `../RESEARCH.md` e `../BENCHMARK.md`. Não há medição de recall, custo ou latência.
