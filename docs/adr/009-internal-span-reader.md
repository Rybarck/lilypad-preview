# ADR-009 — Leitura interna de spans

Status: experimental; 2026-11-25.

O leitor resolve a revisão dentro de um snapshot específico, verifica sessão e grant antes de acessar conteúdo, confere o texto e o span e revalida a sessão antes do retorno ao host confiável. IDs inacessíveis, ausentes e snapshots incorretos resultam em erro genérico. IDs não são globais entre tenants. O leitor não executa busca, expansão ou publicação.

O scope da revisão é metadado histórico; uma fonte reclassificada ou removida exige autoridade atual por tenant e documento, ainda inexistente. A revalidação final não elimina a corrida antes de uma divulgação externa. Para publicar, o host precisa autenticar o destinatário e coordenar o commit de divulgação com a autoridade que controla revogação e classificação; um callback ou check seguido de envio não é suficiente. Não integrar esse leitor a dados protegidos, Studio ou cliente externo enquanto essas garantias não existirem.

Testes devem cobrir reclassificação, exclusão, acesso histórico, revogação antes e durante o commit, ausência de vazamento em ranking e trace, e suportes com múltiplas evidências. Condições e ramos futuros devem distinguir AND/OR de aplicabilidade dos grupos de suporte; não inferir XOR, sequência ou executar predicados.
