# ADR-008 — Snapshot e política em memória

Status: blocos experimentais isolados; 2026-11-25.

Um snapshot textual imutável valida tenant, metadados de revisão e hash do conteúdo; limita tamanho e aceita uma revisão por documento lógico. O ID é hash determinístico do manifesto ordenado, inclusive tenant e metadados. O objeto entrega seus registros ao detentor: não é fronteira de autorização ou persistência, e não congela permissões históricas.

Uma política em memória aceita grants explícitos por tenant, sujeito e escopo e emite sessões associadas à identidade da instância para um host previamente confiável. Qualquer mudança efetiva invalida todas as sessões; ausência de grant, tenant divergente, sessão estranha ou antiga nega acesso. O host autentica e controla a administração; o componente não autentica, não expira sessões, não limita emissão e não isola código no mesmo processo.

Estes blocos não foram integrados ao Studio, índice ou grafo. Não fazem publicação atômica com revogação e não autorizam tratar o sistema como seguro para dados protegidos. O próximo adapter deverá filtrar antes de estatísticas, ranking, cada salto e materialização; coordenar a divulgação com a mesma autoridade de revogação; e resolver IDs de evidência dentro do tenant/snapshot, pois os IDs atuais não incluem tenant. Sem essas garantias, falhar fechado. `BudgetMeter` passa a explicitar a verificação de profundidade e fanout que o medidor cumulativo já fornecia.
