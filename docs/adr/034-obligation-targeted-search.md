# ADR 034 — Busca interna por obrigações fornecidas pelo host

Status: experimental, 03/12/2026.

O host confiável pode fornecer até dez `ObligationQuery`, cada uma com ID,
descrição e consulta próprios. Após a busca inicial, cada consulta é buscada
com os mesmos filtros de ACL e vigência e com o mesmo orçamento cumulativo;
spans encontrados podem semear a expansão e ficam ligados à obrigação no bundle.
Buscas completadas permanecem em resultado parcial quando o orçamento se esgota;
buscas não iniciadas ou incompletas são indicadas como lacunas. A sessão é
revalidada e a revogação invalida o resultado completo.

Uma coincidência lexical não comprova suporte semântico. Assim todas as
obrigações permanecem `unknown`, incluindo as com trechos candidatos, e sua
fundamentação precisa de validação posterior. O sistema não descobre obrigações
automaticamente nem afirma cobertura suficiente. O caminho é host-only: ainda
não há publicação coordenada com revogação. `examples/internal_procedural_bundle.py`
exercita obrigações sintéticas e uma lacuna.

`nexus.evaluation.comparison.compare_saved_predictions` compara previsões já
produzidas para dois ou mais métodos, sobre o mesmo gold e matching exato, e
preserva consultas ausentes no relatório. Ele não implementa isolamento de
processos ou gold, não verifica ACL, suporte semântico ou equiparação de custo,
nem constitui EnterpriseBench independente; essas garantias continuam pendentes.
