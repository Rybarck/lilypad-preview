# ADR-007 — Candidatos textuais e avaliação offline

Status: aceito para experimentação local; 2026-11-25.

Para avançar sem presumir provedores de LLM ou simular um grafo, o extrator recebe uma revisão textual já autorizada e reconhece apenas cláusulas simples com operadores explícitos `requer`, `exige` e `requires`. Emite texto original e span verificado, direção ação → requisito, origem textual explícita e status candidato. Negação, condições, alternativas e outras construções são conservadoramente descartadas quando reconhecidas; esse filtro não é análise semântica, e os candidatos podem conter erros ou omissões. Não há ordenação, fusão de entidades nem autoridade estabelecida. A análise do Studio limita sentenças e candidatos e informa truncamento.

O laboratório passa a oferecer BM25 por trecho além de sobreposição de termos, ambos sobre o mesmo corpus local e sujeitos às mesmas limitações de autorização. Não há alegação de comparação empírica ou superioridade. Cálculo de estatísticas ocorre sobre corpus pré-autorizado; não usar este código em fronteira multiusuário ou com dados protegidos.

O avaliador offline lê predições previamente salvas e gold separado, sem chamar retrieval. Calcula correspondência exata de IDs e exporta JSON/CSV, declarando denominadores indefinidos e previsões ausentes. Ele não comprova que o processo produtor esteja isolado do gold, não avalia ACL nem suporte semântico e não substitui o EnterpriseBench. Um runner futuro deve impor esse isolamento e registrar configurações e revisão do dataset.

Alternativas de extração por LLM ou grafo foram deixadas para adapters e contratos seguros posteriores; simular respostas ou inferir que uma correspondência textual valida uma política foi rejeitado. Nenhuma alteração de contrato do core ou dependência externa é necessária nesta etapa.
