# 07 — Stack e estrutura do repositório

Stack sugerida, não escolha irreversível. Validar APIs, licenças, versões e compatibilidade antes de instalar.

| Camada | MVP | Evolução |
|---|---|---|
| Core | Python, Pydantic | SDK publicado, tipagem estável |
| Grafo | NetworkX | Neo4j via adapter |
| Índice | texto local, embeddings opcionais | Qdrant + busca híbrida |
| Persistência | arquivos/snapshots, SQLite se necessário | PostgreSQL e serviços persistentes |
| IA | interface de LLM e fake para testes | LangChain, modelos configuráveis |
| Orquestração | loop determinístico limitado | LangGraph adapter |
| API | CLI/SDK | FastAPI |
| Interface | export JSON/trace | React, TypeScript, Sigma.js, React Flow |
| Avaliação | Pytest, métricas próprias | benchmark escalável, Ragas opcional |
| Infra | ambiente local | Docker Compose |

## Estrutura-alvo
```text
nexus/
  AGENTS.md
  context/                 # este pacote de contexto
  src/nexus/
    core/                  # schemas, interfaces, budgets
    ingestion/             # parsers, chunking, metadata
    extraction/            # extractors, entity resolution
    atlas/                 # graph.py, clustering.py, routing.py
    processrag/            # discovery.py, reconstruction.py
                           # retrieval.py, scoring.py, validation.py
    storage/               # local + adapters
    security/              # ACL, tenant, provenance checks
    integrations/          # langchain.py, langgraph.py
    evaluation/            # metrics, traces
  apps/api/                # posterior
  apps/studio/             # posterior
  benchmarks/enterprisebench/
  datasets/axiom-industries/
  examples/
  tests/{unit,integration,security}/
  docs/{adr,research}/
  pyproject.toml
  README.md
  .env.example
```

Não criar diretórios vazios em excesso. Desenvolver vertical slice primeiro. Repositório deve funcionar sem frontend, sem Docker e sem API key para testes determinísticos. Integrações opcionais por extras de dependência; não poluir core com imports pesados.

## API pública desejada
```python
from nexus import KnowledgeEngine

engine = KnowledgeEngine(...)  # configurar adapters e política de acesso
engine.ingest('./company_documents')
engine.atlas.build()
result = engine.processrag.retrieve(
    query='How do we onboard a new employee?',
    principal=principal,
    token_budget=4096,
)
print(result.process_candidates)
print(result.evidence)
print(result.missing_information)
```
Exemplo de ergonomia desejada; API ainda não existe. A ingestão também requer contexto administrativo autorizado, omitido apenas para simplificar o trecho. Arquiteto deve harmonizar assinatura com `RetrievalRequest`.

## Rotina de engenharia
Configuração de projeto com lockfile, lint/type check e pytest; CI para testes sem rede por padrão. Fixtures explícitas e experimentos externos opt-in. Separar resultados de benchmark, segredos, caches e corpus privado do Git. Criar ADR para armazenamento, representação de processos, resolução de entidades, autorização e avaliação.
