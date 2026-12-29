# ADR 036 — Entrega em processo e avaliação de revisões

Status: experimental, 03/12/2026.

`MemoryEvidenceAuthority` pode emitir uma capacidade `LocalRecipient` vinculada
pelo host a tenant e sujeito e uma sessão exclusiva para essa capacidade. A
operação `deliver_local_bundle` valida todos os spans, grants históricos e
atuais e o snapshot, e atribui o bundle completo com seus trechos à capacidade
do destinatário enquanto mantém o mesmo lock usado para revogação. Essa
atribuição é o commit de divulgação ao destinatário em processo, e não uma
fila pendente ao host. Falha de qualquer validação não entrega partes. A
revogação que obtiver o lock primeiro impede a entrega; um commit anterior à
revogação não pode ser desfeito. Não há callback arbitrário nem streaming.

O host deve autenticar e vincular o dono da capacidade e produzir o bundle
apenas com dados autorizados. Conferir spans não prova que todo texto derivado
de um bundle arbitrário seja autorizado ou semanticamente sustentado. Python
no mesmo processo não isola código, e esta operação não autentica usuários,
não é durável e não coordena envio em rede, múltiplos processos ou transporte
ao Studio. Não constitui fronteira de publicação para clientes externos ou
dados protegidos; em particular, copiar uma entrega local posteriormente para
uma conexão é uma nova divulgação que precisa de sua própria coordenação.

`evaluate_review_report` calcula matriz de confusão para as três decisões do
revisor e contabiliza separadamente falhas, ausência de evidência e decisões não
realizadas. Requer gabarito previamente preparado e autorizado e não comprova
independência, qualidade da anotação, identidade do revisor ou suporte das
citações. O `LiteralRequirementReviewer` é uma baseline local que confirma
somente requisito simples idêntico a todos os trechos fornecidos e se abstém
nos demais casos; não é verificador de equivalência semântica. Em três casos
sintéticos de teste confirmou um literal e absteve-se em uma paráfrase e uma
contradição. A amostra não é independente nem sustenta confiabilidade geral.
Não há revisor semântico geral ou autenticado validado.
