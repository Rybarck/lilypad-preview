# ADR-005 — Avaliação e governança de contratos

Status: aceito como protocolo; benchmark ainda não implementado; 2026-11-25.

Decisão: gold não entra no processo, volume ou interface de retrieval; avaliador independente abre rótulos somente após salvar predições. Manter separação por famílias, seeds e documentos, auditoria de spans e manifestos com hashes. Comparar baselines, ablações, evidências, dependências, abstenção, custos totais e segurança, conforme `../BENCHMARK.md`. Segurança é gate, não parcela compensável por recall. Corpus sintético smoke é teste de engenharia, não demonstração de generalização.

Core e segurança pertencem ao integrador: qualquer alteração de contrato precisa ser acordada e versionada antes de execução paralela. Cada agente possui arquivos e testes próprios; integração sequencial por gates, evidência real de comandos e resultados. A fundação atual não constitui aceite G0 completo enquanto contratos, adapter de autenticação, fixtures e ambiente de testes não tiverem sido integrados e revisados.

Alternativas: aferir só fluência ou LLM-as-judge oculta falhas de evidência e ACL; usar gold para criar obrigações vicia o método. Ambas rejeitadas. Persistem limitações de datasets sintéticos, julgamentos de suporte e custo de rotular dados reais autorizados.
