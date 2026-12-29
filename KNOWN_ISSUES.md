# Problemas conhecidos

- Chat e checkpoints são locais, não criptografados e não autenticam usuários. Não há ACL, reautorização em provider, publicação coordenada ou isolamento multiprocessos. A invalidação de geração é conservadora e não garante revogação, especialmente contra restauração ou alterações externas de bancos. Histórico antigo permanece em disco até exclusão; exclusão não é apagamento forense.
- Streaming com fontes só divulga o resultado após validação de referências; apenas conversa direta transmite deltas de texto. Cancelamento é cooperativo e uma chamada bloqueante pode continuar até o timeout. Resumos são gerados pelo modelo e podem omitir ou distorcer informações. Ferramentas autorizadas de Atlas/processos e execução com modelo real não estão concluídos.

- OpenRouter transmite documentos e consultas ao serviço externo e pode gerar custos; não há contabilização nem teto cumulativo. Catálogo, preços, disponibilidade e suporte a schema dependem do provedor; a integração não foi validada com chave real.

- O experimento semântico não aplica ACL, não controla publicação/revogação ou orçamento global, não valida suporte semântico das citações e não impede prompt injection. Índice em memória exige configuração e revisão de embeddings estáveis; servidor local Ollama pode encaminhar modelos externamente.

- A busca interna pré-filtrada revalida política ao final, mas há corrida entre revalidação e divulgação; não é publicação segura. Aceita orçamento cooperativo opcional, mas o parser não é interrompível; não possui autenticação nem isolamento de processo. Não conectar a clientes ou dados protegidos.

- A expansão local de candidatos usa no máximo 20 trechos como sementes e igualdade textual exata; pode omitir relações ou conectar rótulos homônimos. É apenas para corpus integralmente pré-autorizado e não valida identidade, suporte ou suficiência.

- Autenticação e ACL integradas à recuperação não estão implementadas; não usar com dados sensíveis. Há apenas uma política experimental isolada em memória.
- Não há garantia de isolamento de tenant, filtragem pré-ranking, revogação ou publicação atômica.
- A verificação de spans testa integridade, não autoridade da origem, suporte semântico ou permissão. `EvidenceSpan` não contém tenant: o armazenamento deve resolver revisão dentro da sessão autorizada.
- Parser recebe bytes previamente autorizados; não implementa acesso a arquivos, persistência ou extração.
- Faltam publicação autorizada de snapshots, integração dos schemas de condições e alternativas e ProcessRAG. O Atlas navegável atual é apenas uma visualização local de candidatos `/api/candidates`, sem ACL, comunidades semânticas ou expansão autorizada; consulte ADR 018. Um snapshot textual imutável e um grafo candidato interno existem em memória e continuam host-only. O extrator não valida suporte semântico nem entende linguagem natural de forma geral; a avaliação estrutural de suporte tampouco valida conteúdo.
- As buscas lexical, vetorial/híbrida opt-in e respostas geradas existem no Studio experimental, mas não implementam ACL, tenant ou orçamento cumulativo; não use com dados sensíveis. Não existe estratégia de retrieval pelo grafo autorizado ou ProcessRAG. O benchmark disponível mede apenas o renderer sintético, não qualidade de recuperação.
- O Studio persiste fontes e conversas localmente em SQLite sem criptografia, mas não isola outros usuários ou processos locais. A proteção de host/origem/token não substitui autenticação. Não disponibilizar o serviço na rede.
- O SDK local não estabelece fronteira contra código malicioso no mesmo processo.
- O avaliador offline compara IDs exatos e não mede suporte semântico, ACL ou qualidade de processos; não garante isolamento entre o produtor das predições e o gold.
- A política em memória limita o número de sessões, mas não as autentica, expira ou libera individualmente, nem oferece publicação atômica; suas operações administrativas exigem host confiável. IDs de evidência não incluem tenant e devem ser resolvidos no namespace autorizado do snapshot.
- O leitor interno verifica escopos histórico e atual por meio de um registro experimental em memória; esse registro não está coordenado atomicamente com a política. Uma revogação depois da última verificação pode ocorrer antes da divulgação; não usar o leitor como fronteira de publicação.
- A autoridade unificada experimental serializa apenas o commit de um span em uma outbox interna. Não autentica nem entrega ao destinatário, não trata bundles ou suportes múltiplos, não persiste e não coordena transporte ou múltiplos processos. Não é `AuthorizedPublisher`.
- O grafo candidato interno não filtra ACL, não possui deadline nem API de travessia e agrega nós por igualdade textual exata. Só pode ser construído e inspecionado pelo host sobre corpus previamente autorizado; não expor ao Studio ou clientes. Schemas de condições conferem estrutura, não autenticidade ou semântica das fontes.
- O benchmark de 1k/10k/100k nós mede somente o renderer sintético, não busca ou escala de produção. Resultados e limites do snapshot estão em `DEVELOPMENT_STATUS.md` e ADR 018.
- Exportação de relatórios exige hard links no sistema de arquivos dos destinos; uma falha entre publicações pode deixar apenas o primeiro arquivo completo. Não há transação para o par.
