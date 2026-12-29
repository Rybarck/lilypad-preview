# ADR 039 — Ligações automáticas no laboratório local

Atualização: o ADR 040 registra embeddings locais automáticos para as conexões Codex Legacy e ChatGPT.
O ADR 041 substitui a indexação síncrona do Studio por uma fila em segundo plano.

Status: experimental. O Studio utiliza `lightrag-hku==1.5.8` como dependência
opcional e os providers de geração e embeddings configurados no servidor. A
entrada `python -m nexus.studio` habilita o fluxo; instâncias Python existentes
de `StudioServer` preservam o comportamento anterior e podem ativá-lo com
`knowledge_linking=True`. A importação e a remoção de fontes exigem ambos.
Alterações preparam uma cópia
isolada do índice local; LightRAG insere ou remove documentos e o SQLite publica
o corpus e o identificador da cópia junto com a projeção do grafo na mesma
transação. Falhas anteriores ao commit preservam a revisão publicada. A troca
de modelos força reconstrução na próxima consulta ou abertura do Atlas.

O grafo contém entidades e relações extraídas como candidatas, e até três
vizinhos semânticos por entidade entre as primeiras 100 entidades com evidência
(cosseno mínimo 0,84). Similaridade não significa fato ou causalidade. Spans
só são atribuídos quando o texto de um chunk ocorre de forma única e exata na
fonte correspondente. O Atlas mostra esses nós e fontes; comunidades são
calculadas sobre as arestas e a simulação usa pesos limitados. A busca do agente
expande no máximo uma aresta, incluindo referências explícitas, e registra os
caminhos e evidências adicionais. O ProcessRAG local continua produzindo apenas
candidatos, sem inferir execução ou ordem de processo.

Comandos explícitos como `Crie uma pasta "Políticas"` e `Mova o arquivo
"manual.md" para a pasta "Políticas"` alteram somente metadados do projeto.
Conteúdo de documentos não é interpretado como comando de organização.

As fontes e o índice são dados locais em texto aberto, restritos a um host
confiável e corpus não sensível previamente autorizado. Não há ACL, isolamento
multiusuário nem coordenação de revogação. As chamadas podem enviar fontes ao
provider selecionado. A indexação ocorre sincronicamente e pode demorar; não há
orçamento cumulativo de custo. Uma falha durante limpeza ou interrupção após o
commit pode deixar diretórios antigos órfãos; não há garantia de exclusão segura
dos arquivos. A lista de evidências de origem do LightRAG pode ser truncada.
Este fluxo não foi validado com um modelo real nem mede qualidade de extração.

Teste opt-in: `NEXUS_TEST_LIGHTRAG=1 python -m unittest tests.unit.test_light_index`.
O teste usa LightRAG real e providers sintéticos, e exercita inclusão, expansão,
resposta citada, falha de provider, reinício e remoção; não comprova qualidade
semântica de um modelo ou conformidade de produção.
