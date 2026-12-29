# ADR-013 — Busca lexical interna com pré-filtragem

Status: protótipo experimental, 2026-11-26.

`MemoryEvidenceAuthority.search_internal` seleciona, sob o lock da autoridade, somente registros cujo tenant corresponde à sessão e cujos escopos histórico e atual têm grants. Somente esses registros são fragmentados e classificados por sobreposição de termos. Não usa estatísticas globais de registros negados. Uma mudança efetiva de política ou fonte invalida a sessão; a checagem após o cálculo descarta o resultado inteiro, inclusive em alterações revertidas. O resultado contém spans e texto apenas para o host confiável.

A computação acontece fora do lock: uma revogação pode ocorrer durante o processamento interno, mas invalida o resultado na revalidação. Uma revogação também pode ocorrer após essa checagem, antes de qualquer entrega. Portanto, esta API não é fronteira de divulgação, não implementa `AuthorizedPublisher` e não deve ser ligada ao Studio, a clientes ou a corpus protegido. A outbox interna tampouco garante entrega coordenada. Não há autenticação, persistência, isolamento de processo ou deadline cooperativo; limites de snapshot e 10.000 chunks limitam tamanho, não tempo. Exceder o teto de chunks falha sem ranking parcial. O orçamento cumulativo e a expansão de grafo autorizada continuam pendentes.

O próximo gate exige coordenação de entrega com revogação, processamento cooperativo com orçamento e testes adversariais de canais indiretos. Nenhuma alegação de segurança ou desempenho de produção decorre deste protótipo.
