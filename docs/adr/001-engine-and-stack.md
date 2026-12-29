# ADR-001 — Núcleo independente e MVP local

Status: aceito para fundação; 2026-11-25.

Contexto: é preciso testar recuperação procedural sem acoplar a biblioteca a UI, framework de agentes ou serviços. O projeto não contém motor implementado.

Decisão: separar contratos do runtime, sem dependências obrigatórias de IA, rede ou UI no core. SDK Python-first, tipos validados e portas estruturais. Primeiro adapter deverá persistir localmente snapshots coerentes e usar busca lexical; NetworkX/SQLite são candidatos a validar. Modelos, vetores, LangChain e LangGraph são plugins opcionais. Construir vertical slice antes de serviços e visualização. Não converter fakes em componentes de produção.

Consequências: setup e testes offline são possíveis; os tipos não fornecem pipeline nem segurança por si. Graph DB, vetores, embeddings, Pytest, lint e type checker só serão adicionados com versões verificadas e teste de instalação. Python 3.12.14 foi observado no ambiente de construção; compatibilidade com outras versões não foi testada. Licença, nome do pacote e distribuição permanecem pendentes.

Alternativas: exigir banco/LLM desde início aumenta custo e torna testes dependentes de credenciais; acoplar LangChain reduz portabilidade. Revisar ao medir limites reais de armazenamento e performance.
