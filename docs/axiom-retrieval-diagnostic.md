# Diagnóstico de recuperação — Axiom Industries

Investigação local em 01/12/2026. O corpus e o histórico são sintéticos. O
Studio é um experimento local pré-autorizado, sem fronteira de ACL para dados
protegidos. O diagnóstico não valida a qualidade de um modelo nem demonstra
que o sistema resolve perguntas diagnósticas em geral.

## Evidência observada

O banco local de conversas continha dez documentos e 60 chunks não vazios.
A reconstrução verificou cobertura integral dos textos e a construção do
índice validou os hashes e spans. Isso confirma o conteúdo persistido atual,
não garante que a importação original preservou todas as fontes externas.
FIN-PAY-005 contém o registro no trecho [1179, 1677): NF-890, PO-556,
REQ-772, R$ 4.800, ausência de aceite técnico da TI no fechamento de 24/11
e estado BLOCKED_RECEIPT. O cabeçalho da seção com Vector Systems ficou no
chunk imediatamente anterior. O ano de 2026 é sustentado pela data completa
de 20/11/2026 no mesmo registro, não por um timestamp completo no fechamento.
Compras, no trecho [1523, 1984), associa o fornecedor à requisição e atribui o
aceite técnico à TI. Isso é um registro até o fechamento, não estado atual.

A mensagem assistente 78 preserva cinco fontes e a atividade `lexical_search`.
O planejador transformou a pergunta específica em “Quais são os motivos pelos
quais um pagamento pode estar bloqueado?”. O BM25 recalculado sobre o corpus
atual reproduziu os cinco scores e spans gravados: 8,33946; 7,31734; 7,18413;
5,98693; 4,45057. O chunk operacional teve score 0, sem termos exatos da
consulta reescrita; portanto era inelegível para a busca lexical, não apenas
ficou abaixo do top 5. Buscas por `BLOCKED_RECEIPT` e `NF-890` o encontram.
O ranking desempata por revisão, offset e ID. BM25 usa k1=1,2 e b=0,75;
palavras funcionais também são pontuadas. A busca híbrida alternativa combina
ranks BM25 e cosseno por RRF k=60; ela não foi a estratégia desse turno.

O histórico confirma que o chunk alvo não foi fornecido ao modelo. Das cinco
fontes fornecidas, duas foram citadas em afirmações válidas; três não foram
citadas. Isso não demonstra se o modelo as considerou, nem prova que as
afirmações citadas são semanticamente sustentadas: só os IDs são validados.
A lacuna sobre quem resolve a pendência é indevida se interpretada como
ausência no corpus: Compras atribui o aceite à TI. A afirmação sobre ausência
de procedimento completo não foi resolvida por esta inspeção; a ausência de
uma lista completa não demonstra que ela existe ou não em todo o corpus.

## Causa e limites do mecanismo existente

- O roteador só distingue `direct`, `search` e `requirements`; não existe
  classe diagnóstica, representação de caso ou obrigação de preservar o
  sentido singular na reescrita. A rota registrada foi `search`.
- Não há classificação de regras, eventos, estados, causas e responsáveis.
  O limite fixo de cinco e a segmentação separam o título e o caso; não há
  recuperação de chunks vizinhos nessa rota.
- O Atlas interno cria apenas relações candidatas `REQUIRES` por uma gramática
  estreita e junção de rótulos exatamente iguais. Não resolve os identificadores
  compartilhados acima como entidades gerais; a extração de requisitos sobre
  este corpus retornou zero candidatos. A navegação existente não foi chamada
  na rota registrada e não conecta esses registros.
- Nenhum estágio de busca direcionada por lacuna ou verificação de completude
  foi executado. Lacunas do modelo dizem respeito ao contexto recebido, não
  provam ausência no corpus. A fonte de compras encontrada por identificadores
  demonstra uma falha de recuperação para a responsabilidade específica.

## Alterações propostas, ainda não implementadas

1. Preservar a pergunta original, representar intenção diagnóstica e termos de
   contexto sem transformar o singular em pergunta genérica. Fazer buscas
   paralelas limitadas; não depender apenas da reescrita do modelo.
2. Indexar evidências de caso e identificadores com proveniência e contexto de
   seção, distinguindo registros observados, estado e data, causa explícita,
   regra e responsabilidade. Identidades e relações são candidatas: resolver
   conservadoramente, manter ambiguidades e não inferir causalidade por união
   de entidades ou proximidade textual.
3. Buscar vizinhos e conexões por identificador com limites de fanout, saltos,
   iterações e tamanho; avaliar se existe progresso e registrar truncamento.
   Uma consulta sem entidade deve buscar casos e apresentar alternativas ou
   pedir esclarecimento quando houver mais de um caso plausível. Não presumir
   que o resultado encontrado é o único caso do corpus.
4. Definir contratos de evidência, datas e trace, depois comparar seleção,
   contexto fornecido e referências aceitas. Declarar “não encontrado na busca”
   em vez de “ausente no corpus” sem cobertura comprovada. Verificar suporte
   semântico separadamente da validação sintática de citações.
5. Antes de usar dados protegidos, aplicar tenant e ACL antes de cada busca e
   expansão, inclusive em índices derivados e traces, com revogação e entrega
   coordenadas; o laboratório atual não oferece essa garantia.

## Antes e depois desta entrega

Antes, a atividade persistida registrava apenas cinco fontes, scores e citações;
não explicava se um chunk não recuperado estava no índice ou por que foi
excluído. Agora `nexus.ai.diagnostics.audit_lexical` produz, para o índice local
atual, ranking completo, score, exclusão por score zero ou limite e correlação
com fontes e citações gravadas. [Trace do caso](axiom-retrieval-trace.json).
Isso melhora a observabilidade; **não altera a resposta do chat**, não fornece
multi-hop nem representa um resultado pós-correção do comportamento.

Para reproduzir com o banco local preservado e Python 3.12+:

```powershell
$env:PYTHONPATH = 'src'
python tools/audit_lexical_turn.py .nexus-data/conversations.sqlite3 78 --output trace.json
python -m unittest tests.unit.test_retrieval_diagnostics tests.unit.test_ai_retrieval tests.unit.test_ai_pipeline tests.unit.test_conversation_agent -v
```

O trace é recomputado sobre o corpus persistido atual. A verificação dos IDs
gravados e a reprodução dos scores corroboram a correspondência neste caso,
mas não comprovam identidade histórica completa do índice. A ferramenta é
somente lexical e o trace pode revelar IDs de todos os chunks; mantenha-o no
ambiente autorizado. Os testes são offline com dados e providers sintéticos;
não são uma avaliação de qualidade de modelo nem uma regressão já corrigida
para o diagnóstico final. Faltam testes de casos múltiplos, conflitos, datas,
expansão e autorização para a solução proposta.
