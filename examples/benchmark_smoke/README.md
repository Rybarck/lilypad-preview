# Smoke sintético de recuperação

Quatro arquivos fictícios e três consultas servem apenas para verificar o fluxo de produção e pontuação por ID de chunk. O gabarito é definido manualmente em score.py. Gere as previsões **antes** de executar a pontuação:

```powershell
$env:PYTHONPATH = "src"
python -m nexus.evaluation.local_predictions --corpus examples/benchmark_smoke/corpus.json --queries examples/benchmark_smoke/queries.json --strategy bm25 --limit 5 | Set-Content -Encoding utf8 bm25.json
python -m nexus.evaluation.local_predictions --corpus examples/benchmark_smoke/corpus.json --queries examples/benchmark_smoke/queries.json --strategy atlas --limit 5 | Set-Content -Encoding utf8 atlas.json
python examples/benchmark_smoke/score.py bm25.json atlas.json
```

Os dois métodos retornam até cinco chunks, mas a expansão faz buscas adicionais; custo computacional não é igualado. O scorer compara IDs exatos, sem sinônimos, equivalências, conflito, ACL, semântica ou latência. Como o gabarito está no repositório, o ambiente não garante isolamento do processo recuperador; o produtor não recebe o arquivo de gold nem o abre. Não usar esses resultados como benchmark de qualidade ou evidência de superioridade.

Execução local de 01/12/2026, uma vez, Python do runtime do Codex: BM25 TP 2, FP 0, FN 1 (recall 2/3); expansão TP 3, FP 0, FN 0 (recall 3/3). A amostra tem três consultas e não sustenta generalização. Sem embeddings ou modelo real.
