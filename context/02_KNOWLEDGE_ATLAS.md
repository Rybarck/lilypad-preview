# 02 — Knowledge Atlas

## Objetivo
Representar a estrutura do conhecimento de uma organização para recuperar contexto com maior precisão e permitir navegação entre áreas. Um mapa não é apenas layout visual: ele precisa participar da busca, localizar processos candidatos e ligar evidências distribuídas entre setores.

## Estado atual
Existe um extrator determinístico limitado de candidatos `REQUIRES` para texto pré-autorizado e um builder de grafo interno derivado de snapshots com spans verificados. O grafo interno não tem ACL ou travessia e não deve ser exposto a clientes. O Studio pode exibir somente a resposta local limitada de `/api/candidates`: relações candidatas, trechos e estados de truncamento.

A interface experimental tem os modos Universo, Foco e Replay, com estilo claro alinhado ao chat. A resposta local de `/api/candidates` inclui metadados dos documentos atuais; cada documento aparece como nó `doc:<revision_id>`, mesmo sem relação candidata. Entidades usam IDs `entity:<rótulo exato>` e arestas preservam somente candidatas extraídas, sem ligação visual inventada do documento à entidade. Componentes conectados e grau são derivados do snapshot, sem comunidades semânticas. O replay usa activities, fontes, lacunas e relações candidatas presentes em metadata persistida; não inventa visitas por nó. Metadata stale e turnos com anexos temporários não são sobrepostos ao grafo do workspace. O recurso continua local, sem ACL, e somente para corpus sintético ou previamente autorizado e não sensível. Exemplos sintéticos de documentos ligados e isolados estão em `../examples/atlas_visualization/`.

O benchmark do renderer cria grafos determinísticos sintéticos com 1k, 10k e 100k nós e mede layout, preparação/upload, envio de desenho, intervalos de frame, picking e memória estimada. Isso mede apenas esta UI e este navegador; não mede retrieval, ingestão, ACL nem o Atlas autorizado. Veja `DEVELOPMENT_STATUS.md` e ADR 018 para resultados e condições.

O extrator rejeita unidades com ponto e vírgula e a continuação imediata de uma linha encerrada por esse sinal. Isso reduz casos de perda de condição, mas pode descartar frases válidas e não resolve contexto entre outras frases ou linhas.

## Exemplo
“Qual aprovação é necessária para contratar um fornecedor de TI?” pode depender de Compras, Financeiro, Jurídico e TI. Uma classificação rígida em um setor perderia regras transversais. O Atlas precisa permitir que entidades pertençam a múltiplos grupos e que a recuperação atravesse fronteiras.

## Modelo conceitual
Organização → unidade → processo → passo/regra/sistema → evidência → documento. Essa é uma visão hierárquica, não uma árvore obrigatória: o grafo contém arestas cruzadas, múltiplas atribuições e comunidades sem classificação conhecida. Consulte o contrato em `04_DOMAIN_MODEL.md`.

## Construção
- Extrair entidades e relações com schemas e referências para spans originais.
- Normalizar nomes e aliases; combinar tipo, tenant, similaridade, contexto e identificadores confiáveis. Evitar merge automático só por similaridade textual.
- Preservar departamentos explícitos em metadados; inferir comunidades semânticas/relacionais separadamente. Comunidades não equivalem automaticamente a departamentos.
- Criar descritores de comunidades com proveniência e escopo de autorização. Começar com metadados explícitos; experimentar Leiden/HDBSCAN depois.
- Materializar adjacências e índices por tipo para permitir expansão controlada.

## Hierarchical Knowledge Routing (HKR)
1. Identificar entidades e processos candidatos pela consulta híbrida.
2. Pontuar comunidades pelo conteúdo autorizado e pelas entidades candidatas.
3. Escolher top comunidades (não apenas uma) e recuperar documentos/processos locais.
4. Expandir relações transversais relevantes, em especial dependências e regras compartilhadas.
5. Manter fallback global quando nenhuma comunidade é adequada ou evidências exigidas estão ausentes.
6. Registrar comunidades visitadas, candidatos, arestas examinadas e motivo da seleção.

A hipótese é reduzir ruído e custo de busca sem perder evidência entre departamentos. Medir recall de evidências, custo, latência, nós explorados e sensibilidade ao erro de roteamento. Comparar com recuperação sem hierarquia e com rota única versus multi-rota.

## API proposta
```python
atlas = engine.atlas.build()
routes = atlas.route(query, principal=principal, budget=budget)
subgraph = atlas.expand(routes, relation_types={"REQUIRES", "SUPPORTED_BY"})
```
Assinaturas preliminares; chamadas reais devem validar principal e orçamento em cada operação.

## Critérios de aceitação
Extrair grafo não trivial a partir de documentos, localizar entidades com aliases, representar relações cross-department, retornar subgrafo com proveniência, impedir acesso por expansão transitiva, e mostrar que o roteamento realmente altera o conjunto de candidatos. Nenhuma comunidade ou relação pode existir somente para desenhar uma demo bonita.
