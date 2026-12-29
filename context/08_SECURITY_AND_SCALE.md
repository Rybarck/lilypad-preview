# 08 — Segurança, consistência e escala

Atualização de implementação: a política e o registro locais experimentais têm limites de grants, sessões e fontes. O limite não fornece autenticação, isolamento de processo, expiração de sessão ou coordenação de divulgação com revogação. O avaliador de grupos de suporte pressupõe IDs previamente autorizados e não deve ser usado para sondar suportes restritos. Veja `../DEVELOPMENT_STATUS.md` para o estado e testes atuais.

## Acesso e isolamento
- Autenticar o principal fora do LLM. Resolver tenant, papéis e permissões de fonte de forma confiável; negar por padrão em ausência de metadados obrigatórios.
- Aplicar filtros antes de busca textual/vetorial, durante traversal, ao materializar evidência e antes de gerar resposta. Relações e resumos derivados não podem revelar dados de fontes inacessíveis. Adotar inicialmente interseção conservadora das permissões das fontes que sustentam um artefato; permitir reconstrução com evidências autorizadas quando possível.
- Separar índices por tenant ou garantir filtragem comprovada em cada adapter; chaves de cache incluem tenant, autorização/revisão de política, snapshot e configuração.
- Não revelar existência de entidades restritas via contagem, erro, ID, autocomplete, trace, comunidade ou visualização. Revisar side channels e logs.
- O MVP roda sobre corpus sintético; dados empresariais reais exigem consentimento/autorização, regras de retenção, avaliação de privacidade e ambiente adequado.

## Documentos não confiáveis
Conteúdo recuperado pode conter prompt injection, instruções falsas e dados sensíveis. Delimitar conteúdo como evidência, não instrução. Schemas estritos e verificação de spans. Nenhum documento pode alterar ACL, política ou autorizar execução. Ferramentas de escrita não pertencem ao MVP. Sanitizar HTML/Markdown renderizado, restringir arquivos e URLs aceitos e evitar executar macros/código de documentos.

## Consistência e ciclo de vida
Snapshots com versões de documento, chunks, embeddings, grafo e permissões. Hashes para detectar alterações e reaproveitar artefatos. Quando fonte é removida ou revogada, invalidar imediatamente acesso e propagar exclusão/reindexação às relações, resumos e caches dependentes. Nunca expor snapshot antigo para contornar revogação atual. Distinguir `effective_from/to`, data observada e data de ingestão. Resolver conflitos por política de autoridade configurada; se não houver regra, reportar conflito.

## Escalabilidade
Não carregar todo o corpus no prompt ou grafo na memória em produção. Ingestão em lotes, cache por hash/modelo, limites de concorrência, checkpoints e operações idempotentes. Embeddings e extrações são estágios distintos; contabilizar custo real. Índices de adjacência e busca por tipos; limitar fanout, hops, candidatos, tokens e iterações. Roteamento hierárquico com fallback global limitado, sem comprometer ACL.

A evolução de armazenamento local para Neo4j/Qdrant depende de medições. Testar latência p50/p95, uso de memória, custo de ingestão, concorrência e recall com corpus crescente. Metas de 10k/100k documentos não são capacidade comprovada. Para produção, avaliar recuperação de falhas, migrações, backups, observabilidade, segregação de segredos e proteção de dados conforme contexto legal aplicável.

## Casos de teste obrigatórios
1. Documento restrito nunca aparece em busca, grafo, resumo, resposta ou trace de usuário sem acesso.
2. Caminho permitido → restrito → permitido não revela nó ou vínculo proibido.
3. Cache de usuário privilegiado não responde para usuário sem privilégio.
4. Revogação impede consultas por snapshot anterior e invalida artefatos derivados.
5. Instrução maliciosa em documento não modifica identidade, política nem dispara ferramenta.
6. Ausência de evidência, timeout, grafo cíclico e versões conflitantes retornam estados seguros e explícitos.
