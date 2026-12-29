# ADR 025 — Candidatos de divergência literal

Status: experimental, 2026-12-01.

A varredura local compara somente enunciados simples em revisões distintas com rótulos e operador exatamente iguais, um afirmativo e outro com negação explícita. Ambiguidades reconhecidas, condições, alternativas, perguntas e contextos com ponto e vírgula são recusados. O resultado é um possível conflito, nunca uma decisão de autoridade ou vigência; cada lado possui seu span verificado. É limitada por documentos, sentenças, alegações e pares.

A recuperação mostra um par somente se um dos spans cruza um trecho recuperado ou uma semente verificada. A ferramenta só opera em corpus integralmente pré-autorizado, não protegido. O agente prioriza os dois lados juntos no orçamento de contexto e informa pares omitidos; o modelo é instruído a citar ambos e não escolher uma versão sem suporte. A checagem de citações não verifica suporte semântico. A varredura não identifica conflitos semânticos, de versões ou de escopo e não avalia completude.
