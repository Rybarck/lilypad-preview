# ADR 035 — Interface interna de revisão semântica

Status: experimental, 03/12/2026.

`review_internal_obligations` aceita um bundle interno, orçamento separado e
um `SemanticReviewer` fornecido pelo host confiável. Para cada obrigação, lê
novamente apenas os spans a ela vinculados, verifica hashes, escopos atual e
histórico e a data `as_of` fornecida pelo host, e envia os trechos verificados
ao revisor em processo. O mesmo `as_of` usado na recuperação deve ser informado
na revisão; o bundle ainda não carrega essa data. O revisor recebe conteúdo
documental como dados não confiáveis. Não há autorização para transmissão a
provider externo ou execução de ferramentas a partir do documento.

A resposta estruturada indica suporte, contradição ou incerteza, inclui
justificativa e somente pode citar IDs fornecidos ao revisor. Falhas e IDs
alheios geram `review_failed`; falta de evidência gera `no_evidence` e
orçamento esgotado gera `not_reviewed`. A sessão é revalidada depois da chamada
e antes do retorno. O relatório é separado e não altera a obrigação nem
declara fatos validados. `supports` é uma afirmação do revisor, não prova de
verdade, e deve ser interpretada segundo a política de confiança do host.

Cada revisão consome uma iteração e um candidato por evidência. Não há
contabilidade de tokens ou custo, e uma chamada bloqueante não é interrompível;
o prazo é conferido antes e depois. Nenhum revisor real, identidade autenticada,
persistência de revisão ou qualidade semântica foi validado. A revalidação não
coordena divulgação com revogação, e o relatório permanece host-only.
