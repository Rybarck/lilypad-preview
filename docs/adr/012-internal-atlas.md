# ADR-012 — Construção interna inicial do Atlas

Status: experimental; 2026-11-25.

Um builder constrói um grafo interno a partir dos textos de um snapshot de tenant único. Reconhece apenas as cláusulas tratadas pelo extrator limitado, verifica cada span, preserva uma aresta REQUIRES candidata por evidência e identifica nós por texto exatamente igual dentro do snapshot. Não infere aliases, processo, precedência, arestas transitivas ou validação semântica. Limites de sentenças e relações produzem truncamento explícito; ainda não há deadline cumulativo.

O grafo contém dados de todas as fontes e não é uma visão autorizada. Ele pertence exclusivamente ao host de ingestão confiável, não podendo ser usado em ranking, contagens, visualização, expansão para usuários ou dados protegidos. Uma futura travessia deve verificar tenant, ACL atual, fonte, nó, aresta e todos os suportes antes de fanout ou trace, com orçamento e publicação coordenada com revogação. A agregação de texto idêntico não autoriza união de permissões.

Condições e branches têm schemas isolados; AND/OR de aplicabilidade difere de grupos de suporte. Texto permanece inerte, OR não significa XOR, e a presença de passos em um branch não estabelece ordem. Referências são verificadas estruturalmente; autenticidade, autorização e suporte semântico permanecem responsabilidades externas. Não se declara ProcessRAG implementado.
