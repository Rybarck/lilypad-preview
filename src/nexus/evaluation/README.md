# Avaliação offline de evidências

Este utilitário pontua previsões previamente salvas; ele não chama retrieval nem fornece gold ao motor. Não é o EnterpriseBench completo e não verifica o isolamento do processo que produziu as previsões. O responsável pelo experimento deve isolar esse processo e fornecer gold já restrito ao principal e à política aplicáveis.

Ambos os arquivos são UTF-8 JSON, com o mesmo formato, porém com conteúdos separados. Exemplo ilustrativo de esquema (IDs devem vir das revisões e spans reais da execução avaliada):

```json
{"queries": [{"query_id": "q1", "evidence_ids": ["evidence-id-1"]}]}
```

Cada consulta deve ter ID único e cada array deve conter IDs de evidência únicos. Campos extras e IDs de predição desconhecidos no gold geram erro. O mesmo corpus, revisão e chunking são necessários para que IDs exatos sejam comparáveis. Uma consulta presente no gold mas ausente nas previsões conta como predição vazia e é marcada `missing`; não é descartada.

Na raiz do projeto, com `PYTHONPATH=src` e Python 3.12+:

```text
python -m nexus.evaluation --predictions predictions.json --gold gold.json --json report.json --csv report.csv
```

Os arquivos de saída não devem existir e não podem ser o mesmo arquivo. Os dois relatórios são gerados em diretórios temporários junto aos destinos e publicados por hard links exclusivos; ambos os sistemas de arquivos precisam aceitar hard links. Uma falha durante a geração não publica saídas parciais. A publicação dos dois arquivos não é uma transação: se o segundo destino surgir durante a operação, o primeiro relatório completo pode permanecer; arquivos no destino nunca são removidos para evitar apagar conteúdo de outro processo. O JSON inclui resultados por consulta, micro, macro, contagens e limitações; o CSV inclui linhas por consulta e agregados. No CSV, IDs de consulta que um aplicativo de planilha possa interpretar como fórmula recebem um apóstrofo inicial; o JSON mantém o ID original.

O matching é exato por ID: TP é interseção, FP é predição fora do gold e FN é gold ausente na predição. Precisão é `TP/(TP+FP)` e recall `TP/(TP+FN)`; F1 é `2*TP/(2*TP+FP+FN)`. Um denominador zero é `null` em JSON e vazio em CSV. O F1 é zero para predição vazia com gold não vazio ou para gold vazio com predição não vazia; ambos vazios resultam em `null`. Micro calcula as razões após somar contagens. Macro calcula a média por métrica somente entre consultas com essa métrica definida, expondo o número de consultas elegíveis.

O avaliador não mede suporte semântico, sobreposição de spans, grupos alternativos de evidências, autorização, qualidade de processo ou custo. Dados sintéticos pequenos testam apenas o funcionamento do avaliador e não provam desempenho ou segurança.
