# Sign in with ChatGPT no NEXUS Studio

Este recurso permite que o NEXUS Studio local use modelos habilitados para uma conta ChatGPT elegível. Ele usa a autorização oficial Sign in with ChatGPT (SIWC) e a Responses API com bearer OAuth. Não requer uma chave OpenAI API nem cria uma conta de API. Chamadas autorizadas consomem a disponibilidade da assinatura ChatGPT do usuário, sujeita aos limites da conta e às regras da OpenAI.

## Instalação e execução

O Python do Studio precisa ter Python 3.12+, `cryptography`, `keyring`, LangGraph e o backend seguro de credenciais do sistema operacional. Em Windows, crie um ambiente dedicado:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[chatgpt,conversation]"
$env:NEXUS_PYTHON = (Resolve-Path .venv\Scripts\python.exe).Path
.\start-studio.cmd
```

`NEXUS_PYTHON` permite que `start-studio.cmd` use esse ambiente. Em macOS/Linux, instale os extras no ambiente virtual e execute `python -m nexus.studio` com `PYTHONPATH=src`.

No chat, abra **Provedores de IA** e clique **Continue with ChatGPT**. O navegador abre `auth.openai.com`; depois do consentimento, o callback local retorna a sessão ao Studio. Escolha a conta ativa, atualize o catálogo e selecione um modelo. A interface exibe separadamente conexão e autorização de uso do plano. Sem `chatgpt.tokens.use.direct`, o login continua registrado como identidade, mas o provider não faz inferência. A autorização pode ser refeita por **Reauthorize**.

O Studio mostra **Using ChatGPT plan** quando ChatGPT é o provider ativo e **Manage usage** leva a [configurações oficiais de uso](https://chatgpt.com/settings/usage). A OpenAI não documenta um endpoint de totais de uso nesse fluxo; o NEXUS não estima nem inventa consumo. O teste de conexão envia uma solicitação real curta somente quando o usuário marca o consentimento explícito.

## Autenticação e sessões

O cliente independente segue as instruções públicas SIWC. Solicita os scopes `openid`, `profile`, `email`, `offline_access`, `resource.invoke` e `chatgpt.tokens.use.direct`, além do resource `https://api.openai.com/v1`. Usa client ID placeholder `dynamic_agent_client` somente no primeiro registro, salva o client ID emitido e o reutiliza por perfil. Cada tentativa gera verifier/challenge PKCE S256, `state` e `nonce` aleatórios e callback `http://127.0.0.1:<porta>/auth/callback`. O callback exige conexão loopback, Host esperado, caminho fixo e state correto.

O ID token é validado localmente contra JWKS obtido do discovery oficial, incluindo assinatura RS256/ES256, issuer, audience, validade, nonce no login e subject estável na renovação. O refresh token rotacionado é persistido antes de validações de rede posteriores para não reutilizar um token consumido. Renovações por perfil são serializadas; o armazenamento usa transação SQLite para também serializar entre processos.

Tokens de acesso, refresh e identidade são mantidos somente no backend. O banco `chatgpt-credentials.sqlite3` contém estado cifrado com AES-GCM; a chave aleatória fica no keychain/credential manager do sistema via `keyring`. A integração não inicia sem um backend OS seguro e não usa fallback em texto simples. O banco fica ao lado do banco de conversas configurado, ou em `.nexus-data` no diretório atual. Proteja também a conta do sistema operacional e os backups do keychain.

Desconectar tenta revogar o refresh token pelo endpoint publicado no discovery e então limpa localmente tokens, scopes e modelo selecionado mesmo quando a rede impede confirmar a revogação. A interface informa se a revogação foi confirmada. Nome, email, subject, client ID e perfil local permanecem para que a conta desconectada possa ser reconhecida e reconectada; remover manualmente a base e a entrada de chave do keychain apaga também essa identidade local.

## Descoberta de modelos e inferência

Após autenticar, o NEXUS chama `GET https://api.openai.com/v1/models` com o access token OAuth. Só apresenta itens `visibility: list`, usa `slug` no pedido e mostra `display_name` na interface. Disponibilidade é específica da conta e pode mudar; **Refresh models** consulta novamente o serviço. O endpoint não expõe matriz suficiente de capacidades para o NEXUS prometer suporte por modelo.

Um item no catálogo não garante que uma requisição será autorizada ou concluída: a elegibilidade e os limites podem mudar. A confirmação de acesso para uma requisição depende de inferência concluída com sucesso. O catálogo do Codex app-server pode ser local ou em cache e não deve ser tratado como verificação de autorização.

O provider envia `POST https://api.openai.com/v1/responses` com `store: false`, `stream: true`, o slug escolhido, as mensagens não-system em `input` e as mensagens system em `instructions`. O adaptador atende ao contrato de chat usado pelo Studio e suporta JSON Schema (`text.format`). Só considera uma resposta concluída após `response.completed`; `response.failed`, `response.incomplete`, cancelamento ou fechamento prematuro são falhas explícitas. Metadados de tokens são exibidos apenas quando vêm no evento oficial `response.completed`.

O fluxo não usa um endpoint de embeddings de assinatura. Com provider de embeddings configurado separadamente, o Studio continua usando índice vetorial; sem ele, usa busca BM25 lexical e não chama isso de busca semântica. As credenciais ChatGPT não são usadas para embeddings.

## Providers e escopo atual

### Codex Browser (Legacy) — autenticação experimental

O Studio também permite iniciar o login pelo navegador usando o `codex app-server` oficial. Ele procura o executável no `PATH` e na instalação do Codex Desktop no Windows; opcionalmente, `NEXUS_CODEX_EXECUTABLE` aceita um caminho absoluto explícito. O processo usa um `CODEX_HOME` separado, em `.nexus-data/codex-legacy` ou ao lado do banco de conversas, e exige `cli_auth_credentials_store="keyring"`. O próprio Codex controla a sessão e suas credenciais; o NEXUS não as lê. **Verificar conexão** consulta o estado, **Desconectar** solicita logout ao runtime e **Consultar catálogo Codex** mostra nomes retornados pelo runtime, sem afirmar elegibilidade. É necessário um gerenciador de credenciais do sistema funcional; não há fallback configurado para arquivo de credenciais em texto simples.

Após conectar, consulte o catálogo, selecione o modelo e clique em **Usar Codex para geração**. O NEXUS envia turnos efêmeros ao app-server, oferece streaming e solicita saída estruturada quando necessário. O catálogo pode ser local ou em cache; uma resposta concluída confirma o acesso para aquela solicitação. A seleção deve ser refeita após reiniciar o Studio. O Codex gerencia a renovação da própria sessão; persistência e renovação ainda não foram verificadas com uma conta real.

O processo usa diretório separado, ambiente de execução vazio, sandbox somente leitura e recursos de shell, apps, plugins, imagens, metas e multiagentes desativados. Uma auditoria local sem credenciais com o binário instalado e o modelo `gpt-5.4` observou uma requisição sem ferramentas anunciadas. Essa verificação não prova o comportamento de outros modelos, versões ou da autenticação real; a integração deve ser usada somente com fontes autorizadas e não sensíveis. A conexão e a inferência não foram testadas com contas Free ou Plus. Veja o ADR 021.

O provider ChatGPT participa da seleção de geração ao lado de Ollama e OpenRouter. Seleção explícita fica registrada localmente; escolher outro provider não remove contas ChatGPT. Uma falha de autorização, rate limit ou sessão não alterna automaticamente para um provider pago. OpenRouter continua usando sua própria chave configurada em memória; Ollama continua local/configurável de forma independente.

Esta entrega cobre geração conversacional do Studio, não todas as operações futuras enumeradas no roadmap. O estado atual do repositório ainda não implementa um pipeline completo de Knowledge Atlas/ProcessRAG, nem sobrescritas de modelo por extração, descoberta de processos, raciocínio de grafo, agentes ou benchmark. O provider não implementa chamada de ferramentas, parâmetros de raciocínio nem adaptador async LangChain/LangGraph. Não prometer esses recursos até que as respectivas interfaces existam e sejam integradas e testadas.

## Uso, limites e recuperação

- `subscription_sharing_usage_limit_exceeded` ou HTTP 429: a operação falha com orientação para verificar `chatgpt.com/settings/usage`. Não há inferência de horário de reset nem retry automático.
- `subscription_sharing_usage_unavailable` ou erro transitório: as credenciais são preservadas; o usuário pode tentar novamente depois.
- `subscription_sharing_user_not_eligible`: informe que a conta/workspace não é elegível. Não tente contornar a restrição.
- Consentimento ausente: entrar novamente e autorizar o scope de uso do plano.
- `401`/sessão inválida: reautenticar. Um refresh inválido exige novo login.
- Modelo indisponível ou rejeição de parâmetro: atualizar catálogo e selecionar outro modelo permitido.
- Se a resposta estruturada vier inválida, o Studio não exibe as afirmações sem validação. Perguntas sobre documentos, arquivos, anexos ou currículos seguem para busca; citações ausentes ou fora das fontes recuperadas são omitidas e aparecem como lacunas. Confira se o currículo foi adicionado às fontes ou anexado ao turno e tente novamente.
- Sem armazenamento seguro: instalar os extras e configurar o keychain do SO; o NEXUS mantém a integração desativada enquanto indisponível.

O Studio não repete inferência automaticamente: uma resposta parcial pode ter consumido uso. Cancelamento interrompe o consumo local do stream, mas não garante que o serviço remoto interrompa processamento já aceito. Não há fila de ingestão SIWC, retomada de jobs de milhares de documentos ou gerenciamento de concurrency dedicado neste provider.

## Docker, hospedagem e licença

O callback é aberto pelo navegador do usuário e escuta em loopback na máquina local. O NEXUS precisa executar no mesmo host de rede acessível ao browser. Um container Docker comum tem outro namespace loopback e portas aleatórias não são publicadas; portanto SIWC através de Docker não é suportado. Não exponha o callback ou o Studio na rede, nem encaminhe tokens para uma interface remota. Hospedagem central/comercial exige avaliação própria de requisitos, elegibilidade, consentimento, isolamento de conta e termos aplicáveis; este conector local não concede esses direitos.

A implementação Python é independente e não incorpora código do [Sign-in with ChatGPT DevKit](https://github.com/openai/sign-in-with-chatgpt-devkit), cujo repositório declara licença Noncommercial v1.0. Consulte documentação e termos oficiais SIWC antes de distribuir ou alterar o produto; o protocolo público não elimina requisitos de elegibilidade ou licença.


## Validação sintética de 01/12/2026

Uma sessão SIWC existente e autorizada foi usada com seleção temporária de gpt-6.2-sol; um teste direto e outro pelo HTTP local concluíram usando exclusivamente documentos sintéticos em memória. O teste HTTP produziu fontes, candidatas, conflito e lacunas. Os scripts `tools/verify_chatgpt_synthetic.py` e `tools/verify_chatgpt_http_synthetic.py` são opt-in e exigem `--consent`; consomem uso real. A preferência de modelo não foi alterada. Esses testes não validam todas as contas, modelos, reautenticação ou qualidade geral, e não substituem o procedimento manual completo abaixo.

## Teste manual de ponta a ponta

Os testes automatizados simulam endpoints, tokens e streams; eles não autenticam uma conta nem gastam disponibilidade de assinatura. Para verificar o fluxo real:

1. Use uma máquina local com backend de keychain ativo e instale os extras conforme acima.
2. Inicie `start-studio.cmd` e confirme que a URL mostrada é `127.0.0.1`.
3. Abra **Provedores de IA → Continue with ChatGPT**, autentique-se em `auth.openai.com` e conceda ou recuse separadamente o uso do plano. Nunca digite senha em NEXUS.
4. Verifique que identidade e autorização aparecem como estados distintos; se o scope de plano foi concedido, atualize modelos e selecione um slug listado.
5. Leia a confirmação de consumo da assinatura. Marque o consentimento e use **Test connection** para uma chamada real. Confirme uma resposta e usage apenas se o serviço os reportar.
6. Reinicie o Studio e confira a recuperação da sessão sem novo login, desde que os tokens sigam válidos.
7. Desconecte a conta, observe se a revogação remota foi confirmada e confira que ela deixa de estar autorizada localmente. Em falha de rede, confirme que os tokens locais foram mesmo removidos.
8. Configure/selecione outro provider e confirme que a inferência passa a usar a escolha explícita. Não use documentos sensíveis durante a verificação.

O procedimento manual completo, incluindo renovação após reinício e desconexão, não foi integralmente executado; registre seus resultados se o realizar.

A seleção de modelo do Codex Browser é guardada no banco local do Studio, sem guardar tokens nessa preferência. Ao reiniciar, o Studio consulta a sessão do runtime e só reativa o provider se a conta continuar conectada; o Credential Manager do sistema continua responsável pelas credenciais. Se a seleção for anterior a esta alteração, use **ChatGPT Free** uma vez: uma sessão já existente será reaproveitada e o modelo será registrado. Mudanças no diretório ou no usuário do sistema, indisponibilidade do armazenamento seguro e revogação ou expiração da sessão podem exigir correção do ambiente ou novo login. O launcher `start-studio.cmd` fixa o diretório de dados na pasta do projeto.
