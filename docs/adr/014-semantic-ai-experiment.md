# ADR 014 — Experimento de IA semântica opt-in

Status: implementação experimental, 2026-11-26.

O núcleo consome capacidades pequenas `embed` e `chat` independentes de framework. Um adaptador Ollama usa HTTP em loopback, modelos de chat e embeddings independentes, respostas não streaming e schema JSON; não instala nem baixa modelos. Extração converte citações literais únicas em spans verificáveis e rejeita respostas inválidas. O índice em memória verifica spans, usa cosseno e fusão de rankings BM25/denso (RRF); a geração aceita apenas IDs de evidências efetivamente recuperadas. Cada afirmação gerada continua candidata: referência válida não prova suporte semântico ou impede prompt injection.

O corpus inteiro deve ser previamente autorizado e não sensível. Nenhum desses componentes implementa tenant, ACL, revogação, publicação coordenada, isolamento de workspace ou controle seguro de segredos. Embeddings e texto são enviados ao provider: um endpoint loopback pode ele próprio encaminhar a modelos externos. O operador deve verificar a configuração; não usar com dados protegidos. Vetores ficam somente em memória. Provider deve permanecer na mesma configuração e revisão de modelo durante construção e consulta; nomes iguais não garantem revisão igual. Não há deadline global, contabilização de tokens/custos, cache seguro, semantic chunking, entity resolution, agentes ou grafo autorizado. Limites de tamanho, lotes e timeout de socket não substituem orçamento cumulativo. Nenhuma comparação ou teste de modelo real foi executado nesta etapa.

Próximos gates: versão e política de provider por índice, orçamento por chamada, acesso autorizado antes de indexar/expandir e ao publicar, avaliação de qualidade e isolamento; então integrar expansão procedural e LangGraph. OpenRouter foi acrescentado posteriormente (ADR 015); integrações diretas OpenAI, Anthropic e Gemini continuam pendentes. O desenho não afirma que RRF ou candidatos de LLM implementem ProcessRAG.

Referências: [Ollama chat](https://docs.ollama.com/api/chat), [embeddings](https://docs.ollama.com/api/embed), [structured outputs](https://docs.ollama.com/capabilities/structured-outputs).
