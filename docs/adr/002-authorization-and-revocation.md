# ADR-002 — Identidade, acesso e revogação

Status: aceito como requisito de segurança, sem implementação; 2026-11-25.

Contexto: grafo, ranking, resumos e traces podem vazar documentos inacessíveis. `Principal` com papéis fornecidos pelo chamador não é autenticação; SDK em processo não protege contra host malicioso.

Decisão: host autentica e gera sessão imutável por mecanismo confiável; tenant e permissões são obrigatórios, negar por padrão. Adapters devem filtrar antes do top-k e em cada salto, inclusive arestas, derivados, traces e agregações. Sem garantias de filtro seguro, adapter não atende ao contrato para dados protegidos. Cache inclui tenant, escopo efetivo, revisão da política, snapshot e configuração. Revogação e deleção atuais prevalecem sobre `as_of` e snapshots passados; invalidar dependentes.

A consulta deve usar protocolo de consistência de autorização com validação atômica na publicação (ou lease/epoch equivalente no host); se indisponível/falhar, recusar ou reiniciar. Verificação no começo e no fim sem atomicidade não elimina corrida. Invariância observável, revogação e isolamento entre tenants são gates de testes; mitigação de timing e infraestrutura ficam pendentes. `Protocol` ou dataclass não confere autenticidade ou segurança por si.

Alternativas: pós-filtrar o top-k vaza ranking/contagens e reduz recall autorizado; snapshot histórico com ACL antiga permite contorno de revogação. Ambas rejeitadas. Interseção dos suportes é segura porém conservadora; liberação por suporte alternativo exige rederivação verificada e testes.
