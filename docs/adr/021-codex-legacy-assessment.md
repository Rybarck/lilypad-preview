# ADR 021 — Avaliação do Codex Browser legado

- Status: integração experimental por app-server, validação real pendente
- Data: 2026-12-01

## Contexto e evidência

O Studio usa SIWC com registro de cliente próprio, credenciais cifradas e Responses API; o ADR 019 continua vigente. O [código OpenCode](https://github.com/anomalyco/opencode/blob/dev/packages/core/src/plugin/provider/openai.ts) distingue o método legado, com PKCE, callback local e identidade de cliente Codex. Isso descreve uma implementação, não autoriza NEXUS a reutilizar essa identidade ou endpoints internos. A documentação SIWC [prescreve a Responses API pública e proíbe direcionar esse fluxo aos endpoints backend-api do ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference).

O [Codex app-server oficial](https://developers.openai.com/codex/app-server/) documenta login ChatGPT gerenciado, renovação, logout, catálogo e eventos de turnos. É uma alternativa arquitetural a investigar, não uma prova de elegibilidade de qualquer conta ou de equivalência com o OAuth SIWC. O [quickstart SIWC](https://developers.openai.com/siwc/quickstart) descreve uso do plano por usuários Plus e Pro elegíveis; não confirma Free para aplicativos terceiros. Não se pode inferir elegibilidade Free a partir do sucesso relatado em outro cliente.

O app-server é um runtime de agente que pode usar ferramentas locais. Não foi identificada uma configuração documentada que garanta ausência de todas as ferramentas. Em [análise no repositório oficial do Codex](https://github.com/openai/codex/issues/58662), um colaborador relata que no CLI 0.154.0 desabilitar shell e usar sandbox somente leitura ainda anunciava `apply_patch`. Isso não prova o comportamento de todas as versões ou do app-server; mostra por que instruções de prompt e apenas um sandbox de leitura não bastam para comprovar a fronteira do NEXUS. O binário local informa `codex-cli 0.166.0-alpha.6`; não foi feito teste de ferramentas ou inferência nessa versão.

## Decisão e consequências

Não copiar a identidade OAuth ou chamar endpoints legados diretamente. Uma conexão experimental usa os comandos de autenticação do app-server oficial, com `CODEX_HOME` separado e `cli_auth_credentials_store="keyring"`; o NEXUS não recebe tokens. O Studio permite selecionar modelos e gerar respostas em turnos efêmeros, com ambiente vazio, sandbox somente leitura e ferramentas desabilitadas por configuração. Uma auditoria com endpoint local sem credenciais observou ausência de ferramentas para o binário instalado e `gpt-5.4`; não estabelece uma garantia geral para todos os modelos ou versões. OpenAI API Key ainda não está disponível no seletor do Studio. O SIWC existente permanece inalterado.

O [guia oficial de app-server para SIWC](https://developers.openai.com/siwc/token-sharing-open-source/codex-app-server) adverte que `model/list` pode retornar catálogo incorporado; somente uma inferência concluída confirma acesso àquele modelo para a solicitação. Nenhuma tentativa deve contornar rejeição de elegibilidade, rate limit ou consentimento.

## Verificação pendente

Ampliar os testes adversariais da fronteira de ferramentas para os modelos e versões suportados e implementar a opção OpenAI API Key. Com contas Free e Plus autorizadas, testar login, inferência, streaming, reinício, renovação, limites e desconexão. Nenhum desses testes reais foi executado nesta investigação.
