# 00 — Project brief

## Visão
**NEXUS — Organizational Intelligence Engine** (nome de trabalho). *Turning enterprise knowledge into operational intelligence.* Empresas não operam como coleções de chunks: operam por processos, políticas, papéis, sistemas e dependências. O projeto pretende representar essas conexões e disponibilizá-las a agentes, sem exigir que cada workflow seja previamente escrito à mão.

Um RAG vetorial básico recupera trechos similares a uma consulta. Em perguntas operacionais, uma regra pouco similar pode ser indispensável para uma resposta correta. Por exemplo: uma consulta sobre criação de acesso pode precisar recuperar uma política de RH, uma aprovação de gestor e uma regra de MFA em documentos de setores diferentes. Um RAG tradicional pode acertar — não se presume que falhe sempre. Nossa hipótese é que a estrutura procedural melhora a cobertura e a rastreabilidade em tarefas desse tipo.

## Escopo estabelecido
- **Knowledge Atlas:** grafo hierárquico de conhecimento organizacional, construído a partir de documentos e metadados; usado de verdade na recuperação, não somente como visualização.
- **ProcessRAG:** recuperação orientada a processos, reconstrução de dependências, regras, condições e evidências distribuídas.
- **Nexus SDK:** contratos Python reutilizáveis; integração com LangChain e LangGraph.
- **EnterpriseBench:** benchmark sintético reproduzível para comparar estratégias e medir contribuição de cada componente.
- **Nexus Studio:** laboratório visual progressivo para importar fontes, consultar e inspecionar evidências e, quando implementados, grafos, processos, traces e benchmarks reais.

## Usuários e aplicações
AI engineers, equipes de TI, gestores de conhecimento, equipes de operações, compliance e desenvolvedores de agentes. Aplicações: onboarding, acesso a sistemas, suporte, compras, reembolso, aprovação de contratos e diagnóstico de requisitos ausentes. Futuramente o motor pode apoiar conhecimento de sistemas municipais como IPM/Atende.Net e GLPi, mas essa integração não é requisito do MVP e depende de autorização.

## Exemplo principal (fictício)
Pergunta: “Como disponibilizo uma conta corporativa para um novo funcionário?”. O sistema deve encontrar evidências sobre vínculo ativo, aprovação de gestor, criação de conta, MFA e ativação; reconstruir as dependências que os documentos realmente sustentam; explicar exceções e declarar etapas desconhecidas. Não confundir conhecimento de um procedimento com a autorização para executá-lo.

## Diferenciação pretendida
Combinar recuperação semântica/híbrida com navegação por comunidades e expansão orientada às obrigações de um processo. Retornar um pacote de conhecimento operacional, e não apenas uma lista de chunks. Evidenciar ganhos em completude, dependências corretas e fundamentação por meio de avaliação comparativa.

## Fora do escopo inicial
Chatbot SaaS completo, ações em sistemas de produção, integração real com prefeitura, compilação automática de skills executáveis, multiagentes complexos, sistema geral de revisão de crenças, manutenção semântica avançada, produto comercial e escala comprovada de 100 mil documentos. Essas são oportunidades futuras, não compromissos de MVP.

## Estado atual
Fundação parcial, laboratório local lexical e builder interno de grafo candidato implementados; consulte `../DEVELOPMENT_STATUS.md`. Atlas navegável e autorizado, ProcessRAG e EnterpriseBench executável continuam pendentes. Nenhum benchmark foi executado. A originalidade científica e a eficácia ainda devem ser investigadas.
