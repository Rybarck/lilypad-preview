# ADR 038 — Pastas locais e adapter de providers

Atualização: o ADR 039 descreve a integração posterior com indexação, busca e comandos explícitos de organização.

Status: parcial, laboratório local. As pastas são metadados SQLite por projeto;
criação e atribuição de fontes não movem nem editam arquivos. A remoção de uma
fonte remove a atribuição na mesma transação que salva o corpus. O Atlas oferece
criação de pastas e associação manual de documentos. A API aceita pasta pai,
mas a interface atual cria apenas pastas no nível raiz. O agente ainda não pode
criar ou alterar pastas por conversa.

O adapter `nexus.ai.lightrag_provider` converte chamadas assíncronas do LightRAG
para os providers síncronos existentes, verifica embeddings e detecta troca de
modelo. Foi verificada a construção de `EmbeddingFunc` com LightRAG 1.5.8 e
provider sintético. Ainda não há indexação conectada ao Studio, publicação
consistente do grafo, expansão da busca, nem teste de aceitação com modelos.
A física aceita peso limitado por aresta; as relações atuais usam peso padrão.

Estes componentes não fornecem autenticação, ACL ou publicação protegida. São
restritos ao laboratório de corpus previamente autorizado e não sensível.
