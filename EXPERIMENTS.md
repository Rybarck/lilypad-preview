# Experimentos

O chat foi testado com LangGraph, SQLite e índice reais e provider simulado; não houve avaliação de modelo real, qualidade semântica, segurança de produção ou benchmark.

O fluxo semântico Ollama foi implementado e os testes de integração usam doubles; não há serviço/modelo disponível neste ambiente e nenhuma inferência real ou avaliação de recuperação foi executada nesta etapa.

A comparação lexical do Studio mede uma execução de cada estratégia na mesma consulta e corpus; não inclui gold nem repetição e não representa um experimento de qualidade ou benchmark. A expansão local de candidatos ainda não foi avaliada comparativamente.

Hipóteses, baselines e protocolo propostos estão em `docs/RESEARCH.md` e `docs/BENCHMARK.md`. Nenhum experimento de recuperação ou benchmark foi executado; testes unitários de contratos e orçamento não medem qualidade, desempenho ou segurança do motor.

O avaliador offline em `src/nexus/evaluation/` pode pontuar predições já salvas contra gold separado por IDs exatos. Os testes de suas fórmulas usam fixtures sintéticas e verificam o software, não desempenho da recuperação. A separação física dos arquivos não demonstra que o processo produtor não leu o gold; o runner futuro deve impor isolamento.
