# ADR 037 — Preparação de proveniência para LightRAG

Status: parcial; não integra indexação, Atlas ou retrieval.

Foi verificada a disponibilidade de `lightrag-hku==1.5.8` e declarada uma
dependência opcional. O pacote usa `full_doc_id` e `content` em chunks e
concatena IDs de origem de registros do grafo com `<SEP>`. O módulo
`nexus.atlas.light_evidence` converte somente ocorrências únicas e exatas em
spans verificáveis do documento correspondente; ocorrências ausentes,
ambíguas ou sem identidade de documento permanecem sem evidência resolvida.
Uma origem verificada não valida a interpretação de uma relação, e a lista
de origens do próprio LightRAG pode estar truncada.

Esta preparação não altera a importação, a persistência, a interface ou a
busca. Ainda faltam o adapter de modelos, a publicação consistente entre corpus
e grafo, a atualização incremental, as conexões do Atlas e do agente, e os
testes de aceitação com modelos. O laboratório continua sem ACL ou fronteira
para dados protegidos. Não há validação com um modelo real nesta etapa.
