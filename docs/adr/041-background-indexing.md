# ADR 041 — Indexação em segundo plano no Studio

O Studio publica o texto e registra a pendência do Atlas na mesma transação
SQLite por projeto. A leitura e a busca textual ficam disponíveis mesmo sem
modelo conectado. A exclusão ou substituição invalida a revisão imediatamente.
A importação, a navegação e a reinicialização deixam as fontes aguardando
início manual. O Atlas oferece Iniciar indexação, Pausar e Continuar indexação
via POST /api/index/start, /api/index/pause e /api/index/resume. A pausa
cooperativa mantém a tarefa em memória e suspende o cronômetro. A chamada
em curso pode terminar. A próxima chamada de extração, a mudança de documento
e a publicação aguardam a continuação. O único worker fica reservado durante
a pausa. Reiniciar o servidor preserva as fontes e o último índice publicado,
mas exige novo início manual. Alterar as fontes cancela o lote desatualizado.
O worker grava apenas o índice, nunca o corpus.
A expansão exige correspondência dos IDs e hashes de todos os documentos.

O chat conectado usa busca lexical enquanto o Atlas está pendente ou em erro.
A busca híbrida volta após a conclusão. Falhas mantêm o texto e permitem
nova tentativa. No Codex Legacy, o worker abre um canal app-server separado por
lote, com o mesmo diretório e armazenamento de credenciais. O chat, o status
e o catálogo usam o canal interativo. Desconectar cancela os trabalhos Codex
pendentes e impede a publicação do lote em andamento. O Atlas exibe progresso e controles. A biblioteca exibe o estado e um atalho para o Atlas.

As alterações em memória são protegidas por lock; o worker usa sua própria
conexão SQLite e só publica no projeto que originou o trabalho. A limitação do
projeto a um host confiável e não sensível permanece: não há autenticação, ACL,
isolamento entre processos nem entrega coordenada com revogação. Uma interrupção
pode deixar diretórios temporários órfãos. A execução de uma chamada de modelo em
andamento depende dos limites do provider e pode continuar até o timeout.

O status de indexação do projeto inclui a fase (preparing, document ou graph),
o nome do documento atual, sua posição entre os arquivos alterados do lote,
o total desse lote e os segundos na fase ou documento. A fila conta revisões,
incluindo a ativa. Outros projetos recebem apenas o indicador de ocupação.
A biblioteca abre o texto extraído da revisão publicada em um painel à direita.

Ao excluir a última fonte, o Studio invalida as tarefas daquele projeto,
sinaliza cancelamento ao Codex e remove a pendência e o grafo no mesmo commit
do corpus vazio. O worker descarta resultados tardios. Uma chamada já enviada
a outro provedor pode terminar antes de o cancelamento ser observado.
Na retomada, uma pendência vazia não inicia o LightRAG.
