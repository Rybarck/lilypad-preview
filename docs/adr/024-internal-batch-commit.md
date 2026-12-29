# ADR 024 — Commit interno atômico de múltiplas evidências

Status: protótipo experimental, 2026-12-01.

A autoridade local agora aceita até 20 spans por lote e 50.000 caracteres totais, além dos limites existentes por span e da outbox. Sob o mesmo lock que serializa revogações e classificação, ela valida sessão, tenant, snapshot, grants atuais e históricos, limites, duplicidade e integridade de todos os spans; só então adiciona todas as entradas internas. Falha em qualquer item não adiciona nenhuma entrada. O commit unitário reutiliza a mesma rotina. Testes incluem fonte sem permissão, hash inválido, duplicata e uma corrida controlada com revogação.

A outbox não é entrega; um lote confirmado antes de uma revogação não autoriza publicação após ela. Não há autenticação, isolamento de processos, durabilidade coordenada, controle de destinatário no transporte ou publicação atômica com revogação. Não conectar esta autoridade ao Studio como fronteira de acesso protegido. O identificador da evidência continua sujeito aos contratos e ao namespace do snapshot; a verificação de hash não demonstra suporte semântico.
