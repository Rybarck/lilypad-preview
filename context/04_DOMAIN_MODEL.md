# 04 — Domain model e contratos

Proposta inicial para revisão pelo arquiteto. Use Pydantic ou dataclasses validadas. IDs estáveis, timestamps UTC, versão de schema explícita e referências verificáveis. Separar identidade lógica de revisão de conteúdo.

## Entidades
| Tipo | Campos específicos sugeridos |
|---|---|
| Organization / Department | name, aliases, parent_id |
| Role | name, department_ids |
| System / Tool | name, aliases, capabilities declaradas |
| Process | name, objective, scope, owner, status |
| Step | process_id, action, actor_role_ids, inputs, outputs |
| Rule / Condition | statement, predicate opcional, applicability |
| Document | source_uri, revision, content_hash, effective_from/to, authority, acl |
| Chunk | document_revision_id, text, span, embedding_ref |
| EvidenceSpan | chunk_id, offsets/página/seção, quote_hash |
| Observation | event_id, case_id, time, activity, source |
| Community | members, hierarchy, derivation, revision |

Campos comuns quando aplicável: `id`, `tenant_id`, `schema_version`, `created_at`, `updated_at`, `provenance`, `access_scope`, `status`. Entidades extraídas não são automaticamente fatos aprovados. Status sugeridos: `candidate`, `validated`, `rejected`, `superseded`, `conflicting`.

## Relações tipadas
| Aresta | Direção / interpretação |
|---|---|
| BELONGS_TO | entidade → unidade/comunidade |
| HAS_STEP | processo → passo |
| REQUIRES | ação ou passo → pré-requisito |
| PRECEDES | passo anterior → posterior |
| GUARDED_BY | passo/ramo → condição |
| GOVERNED_BY | processo/passo → regra |
| PERFORMED_BY | passo → papel |
| USES | passo → sistema/ferramenta |
| SUPPORTED_BY | nó/afirmação → EvidenceSpan |
| CONTRADICTS | afirmação → afirmação incompatível |
| SUPERSEDES | nova revisão → revisão anterior |
| RELATED_TO | associação contextual sem causalidade implícita |

Cada relação deve possuir ID, tenant, origem e destino, tipo, evidências, status, origem (`explicit`, `inferred`, `observed`, `human_validated`), revisão e confiança opcional. Confiança não equivale a probabilidade calibrada nem substitui validação. Uma relação sem evidência deve ser marcada como candidata/lacuna e não usada como fato.

## Exemplo de fragmento candidato
```json
{
  "process_id": "axiom:employee_access",
  "steps": ["validate_employment", "approve_access", "create_account", "configure_mfa", "activate_account"],
  "dependencies": [
    {"type": "REQUIRES", "from": "create_account", "to": "validate_employment", "evidence_ids": ["ev-hr-01"]},
    {"type": "REQUIRES", "from": "create_account", "to": "approve_access", "evidence_ids": ["ev-it-01"]},
    {"type": "PRECEDES", "from": "create_account", "to": "configure_mfa", "evidence_ids": ["ev-sec-01"]},
    {"type": "PRECEDES", "from": "configure_mfa", "to": "activate_account", "evidence_ids": ["ev-sec-01"]}
  ],
  "status": "candidate"
}
```
Exemplo de formato, não saída medida. Não supõe ordem entre aprovação e vínculo. Para processos condicionais, definir `branch_id`, `condition_id` e semântica AND/OR explícita; predicados desconhecidos permanecem em texto, não código executável.

## Contratos públicos (propostas)
```python
class Principal:
    tenant_id: str
    subject_id: str
    roles: set[str]

class RetrievalBudget:
    max_tokens: int
    max_candidates: int
    max_graph_hops: int
    max_iterations: int
    max_latency_ms: int

class RetrievalRequest:
    query: str
    principal: Principal
    budget: RetrievalBudget
    as_of: datetime | None
    snapshot_id: str | None

class EvidenceBundle:
    query: str
    snapshot_id: str
    process_candidates: list[ProcessCandidate]
    evidence: list[EvidenceSpan]
    obligations: list[Obligation]
    conflicts: list[Conflict]
    missing_information: list[KnowledgeGap]
    trace: RetrievalTrace
    status: Literal['sufficient', 'partial', 'not_found']
```
Pseudocódigo de tipos, não módulo Python completo. `sufficient` significa suficiente para obrigações identificadas sob critérios do motor, não prova de completude universal. `Principal` deve ser derivado de contexto autenticado; o LLM não escolhe papéis ou tenant.

## Interfaces sugeridas
`DocumentStore`, `VectorIndex`, `TextIndex`, `GraphStore`, `Extractor`, `EmbeddingProvider`, `AuthorizationPolicy`, `Retriever`, `TraceSink`, `Evaluator`. Definir operações por contrato e criar fake para testes, sem exigir banco ou LLM externo. Todos os métodos de leitura expostos a agentes recebem contexto de acesso ou sessão autorizada imutável.
