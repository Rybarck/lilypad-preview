# 09 — Nexus Studio e divulgação

Atualização: a interface principal agora é o chat; o laboratório fica em `/lab`. Há histórico local, streaming direto, fontes clicáveis e anexos por turno. A proteção multiusuário, ferramentas reais de processos/Atlas e validação com modelos reais permanecem pendentes; consulte ADR 016.

Atualização: seleção de modelos OpenRouter por catálogo no Studio com chave apenas no ambiente do backend. Texto é enviado externamente e pode gerar custos; não há ACL ou orçamento cumulativo. Testado com doubles; sem chamada real validada. Ver ADR 015.

Atualização: o Studio pode habilitar Ollama por argumentos de inicialização para busca vetorial/híbrida e resposta com referências, sobre corpus não sensível e previamente autorizado. O índice é em memória e invalidado em mudanças das fontes; não há ACL ou deadline total para inferência. Testado com provider simulado, sem modelo real. Extração por LLM permanece na API Python experimental.

## Princípio
Interface de engenharia e pesquisa, não dashboard genérico. Deve ser alimentada por outputs reais do SDK e por traces autorizados. Pode existir visualização conceitual identificada como tal antes do motor, mas não apresentá-la como resultado real.

## Estado implementado
Laboratório local em `src/nexus/studio`: demo sintética, fontes locais persistidas em SQLite, importação de arquivos e texto, buscas lexicais, recuperação vetorial/híbrida opt-in, extração limitada de requisitos candidatos e inspeção de trechos e hashes. O índice semântico é em memória. O workspace é local e não há segurança multiusuário; veja README.

O Knowledge Atlas visual tem três modos — Knowledge Universe, Neural Focus e Retrieval Replay — sobre candidatos `REQUIRES` de `/api/candidates` e metadata real persistida. Componentes e grau são derivados localmente; não são comunidades semânticas. Replay não cria visitas por nó e ignora respostas stale e turnos ligados a anexos temporários. O acesso permanece limitado a dados sintéticos ou previamente autorizados e não sensíveis. O benchmark do renderer é sintético e cobre 1k, 10k e 100k nós; não mede qualidade ou escala de retrieval. Extração geral de entidades, comunidades validadas, ProcessRAG, autorização do Atlas e avaliação comparativa de recuperação permanecem pendentes. Não há progresso simulado.

O modo de comparação executa uma vez cada busca lexical na mesma solicitação, sobre consulta, corpus e limite iguais, mostrando resultados e tempos individuais reais. É uma inspeção exploratória, sem gold, repetições ou avaliação de qualidade; comparação automatizada de qualidade e benchmark continuam pendentes.

## Áreas planejadas
| Área | Comportamento |
|---|---|
| Knowledge Explorer | Implementado parcialmente: zoom, filtro por componente conectado, busca de rótulo e foco em vizinhança candidata; sem comunidade semântica ou expansão autorizada |
| Process Explorer | passos, dependências, ramificações, conflitos e lacunas |
| Retrieval Playground | Busca híbrida e comparação lexical exploratórias já disponíveis; orçamento de retrieval e avaliação comparativa de qualidade continuam pendentes |
| Evidence Inspector | Parcial: inspeção local de documento/trecho/span candidato e evidências persistidas; proveniência de expansão autorizada pendente |
| Benchmark Lab | Benchmark sintético do renderer com métricas observadas; comparação de qualidade e custo de estratégias de recuperação continua pendente |
| Workspaces e fontes | Gerenciamento local de corpus, importação e versões; ACL, isolamento multiusuário e autorização continuam pendentes |
| Modelos e API | configurar providers e limites no backend, sem expor credenciais ao frontend |

O playground deverá oferecer Vector RAG, Hybrid RAG, uma baseline de grafo identificada, ProcessRAG e ProcessRAG + Atlas somente quando implementados; comparar com mesmo modelo e orçamentos equivalentes, relatando evidências, caminhos, dependências, regras, lacunas, latência e tokens medidos. O Studio mostrará progresso real por estágio ou indisponibilidade, nunca valores estimados como fatos. Seleção de datasets empresariais sintéticos e importação própria devem usar o mesmo pipeline autorizado.

Estética sugerida: fundo escuro, visual de ferramenta científica, grafos com cores por tipo ou comunidade, tipografia discreta e foco nos caminhos recuperados. Sigma.js para grafo maior e React Flow para processo; avaliar desempenho e acessibilidade.

## Demo pública ideal
1. Indexar corpus Axiom sintético e exibir comunidades que de fato foram construídas.
2. Perguntar como fornecer acesso corporativo a novo colaborador.
3. Visualizar busca inicial, passagem por HR/IT/Security, expansão de dependências e busca de regra de MFA.
4. Inspecionar fontes associadas a passos e condições.
5. Comparar baseline e PAR usando a mesma consulta e orçamento. Exibir os resultados medidos, inclusive falhas.
6. Se faltar evidência, mostrar lacuna em vez de completar artificialmente.

## Lançamento open source
README com instalação real, exemplo reproduzível, diagramas, limitações, modelo de segurança, benchmarks e licença escolhida após avaliação. Separar exemplos com LLM e sem credenciais. Verificar disponibilidade do nome e pacote antes de publicação. Não utilizar marcas ou dados de empresa real na demo sem autorização.

## Estratégia de conteúdo
Hipótese → construção do Atlas → descoberta de processos → algoritmo PAR → benchmark → release. Vídeo curto com grafo real sendo percorrido, código e link do repositório. Publicação em inglês sugerida para comunidade internacional.

Rascunho de post de início (não afirma resultado já obtido):

> Companies don't operate as vector databases. Their knowledge is interconnected through processes, dependencies, policies and systems. I'm building an open-source retrieval engine that reconstructs this organizational structure from unstructured enterprise documents. Knowledge Atlas + ProcessRAG.

Somente usar 'building' quando o desenvolvimento tiver começado; caso contrário, 'exploring'. Evitar números fictícios, claims de inovação inédita ou superioridade não sustentada. A identidade pretendida é engenharia aplicada a problemas reais de retrieval.
