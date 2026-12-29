# ADR-017 — Expansão interna de candidatos filtrados

Status: experimental, 2026-11-30.

A autoridade em memória pode construir um grafo efêmero exclusivamente com as revisões cujo escopo histórico e classificação atual têm grants para a sessão. A filtragem ocorre antes da extração, formação de nós e expansão; mudanças efetivas de grants ou fontes invalidam a sessão e descartam o resultado se detectadas durante o cálculo. O identificador do grafo é o do snapshot filtrado, diferente do snapshot de origem quando há documentos excluídos. Não se deve misturar IDs de nós entre snapshots.

A navegação interna usa rótulos exatos, múltiplas sementes e busca em largura nas duas direções de `REQUIRES`. Cada aresta mantém sua direção e evidência; a navegação não infere precedência, transitividade, identidade semântica nem suporte validado. Limites de sentenças, relações, hops e arestas são explícitos, com truncamento conservador. Nenhuma comunidade, fallback textual ou deadline cumulativo é implementado.

O grafo e o resultado são somente para host confiável: não são uma visão publicável ou uma API segura para clientes. A política pode mudar após a última checagem; não existe entrega coordenada, autenticação, isolamento de processos, cache autorizado ou proteção de dados sensíveis. Não conectar ao Studio nem divulgar contagens, IDs, trace ou rótulos. Implementar publicação coordenada com revogação e aplicar autorização ao acesso posterior antes de declarar o Atlas autorizado concluído.
