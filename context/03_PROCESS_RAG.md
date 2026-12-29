# 03 — ProcessRAG

## Objetivo
Recuperar conhecimento operacional completo o suficiente para responder perguntas sobre procedimentos, mesmo se as evidências estiverem espalhadas em documentos pouco similares entre si. Não é um motor de execução automática de processos.

Estado: ainda não há ProcessRAG. O extrator textual limitado de `REQUIRES` é um produtor de candidatos para estudo, sem reconstrução, ordenação, busca por lacunas ou avaliação de conflitos.

Schemas experimentais de condições, grupos e branches existem em `../src/nexus/process/conditions.py`. Os operadores de aplicabilidade AND/OR são distintos de grupos de evidências; os schemas não executam condições, inferem exclusividade ou ordenam passos. Suporte semântico e autorização permanecem externos.

`../src/nexus/process/support.py` verifica, dentro de limites explícitos, se os IDs fornecidos completam algum grupo de suporte: AND dentro do grupo, OR entre grupos. Distingue ausência de suporte declarado de suporte incompleto. O chamador deve fornecer somente IDs previamente autorizados no contexto correto; presença não demonstra integridade, atualidade ou suporte semântico. Esta função isolada não faz retrieval nem decide que a afirmação é verdadeira.

## Duas tarefas separadas
**Process Reconstruction (ingestão ou consulta):** extrair candidatos a passos, precondições, responsáveis, políticas, efeitos, condições e dependências. Consolidar sem inventar relações e manter alternativas/conflictos.

**Process-Aware Retrieval (consulta):** localizar processos candidatos e reunir evidências para as obrigações necessárias à pergunta; recuperar informação faltante sem carregar todo o grafo.

## Exemplo de corpus fictício
- D1: “A criação de uma conta exige vínculo ativo do colaborador.”
- D2: “Antes de criar a conta, o gestor deve aprovar o acesso solicitado.”
- D3: “Depois de criar a conta, o usuário deve configurar MFA antes da ativação.”

Resultado candidato: validar vínculo e obter aprovação são pré-requisitos da criação da conta; criação precede configuração de MFA; MFA precede ativação. A ordem entre vínculo e aprovação não foi definida, logo não deve ser imposta. As evidências sustentam os passos; não provam que um colaborador específico já possui vínculo ou aprovação.

## Comportamento esperado
- Pergunta de instrução: retornar passos, dependências e condições.
- Pergunta de pré-requisito: focar regras, autorizações e exceções aplicáveis.
- Pergunta de diagnóstico: explicar requisitos possíveis; se estado real não estiver disponível, solicitar evidência ou retornar insuficiência.
- Pergunta sem processo identificado: fallback híbrido; não forçar a existência de um processo.

## Reconstrução
Extrair relações tipadas e agrupar por processo candidato. Relações `REQUIRES` expressam dependência, `PRECEDES` expressa ordem explicitamente sustentada, `GUARDED_BY` associa condição e `SUPPORTED_BY` liga evidência. Dependência não implica necessariamente que duas etapas são adjacentes. Processos podem conter ramificações, etapas paralelas, retornos e loops. Ordenação topológica serve apenas para subgrafos acíclicos de precedência; ciclos precisam ser classificados como loops válidos ou inconsistências.

## Recuperação
Use obrigações tipadas: objetivo, etapas relevantes, regras, condições, evidências e responsáveis quando necessários. Cada obrigação tem estado `unknown`, `supported`, `conflicting` ou `not_applicable` com justificativa. Não confundir cobertura sobre obrigações descobertas com completude real; outras obrigações podem não ter sido descobertas.

O algoritmo PAR em `05_ALGORITHMS.md` começa por uma busca híbrida, expande dependências relevantes, busca lacunas, seleciona evidências e para por orçamento, estagnação ou suficiência estimada. Não usar ground truth do benchmark para criar obrigações na recuperação.

## Saída
Um `EvidenceBundle` contém processo(s) candidatos, passos, dependências, regras, condições, evidências com spans e versões, lacunas, conflitos, trace e status. A geração de resposta é opcional e deve citar evidências; quando não puder verificar um ponto, não deve afirmá-lo como fato.

## Aceitação
O exemplo acima deve produzir duas precondições de criação sem inventar ordem entre elas. Ao retirar D3, deve sinalizar evidência insuficiente para as partes afetadas, quando o requisito for conhecido; não pode fabricar MFA. Ao incluir política conflitante, deve expor o conflito ou resolver por regras explícitas de autoridade e vigência. Deve ser possível recuperar os spans originais e comparar o conjunto recuperado com baseline.
