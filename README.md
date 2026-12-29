# Lilypad 🐸

**Preview em desenvolvimento.** Reúna documentos, explore as referências entre eles no Atlas e faça perguntas sobre suas fontes. O Lilypad é a interface local do motor experimental NEXUS.

[Assistir à apresentação de 25 segundos](motion-lilypad/Lilypad.mp4) · [Ver os arquivos do exemplo](examples/reembolso)

## Teste sem conta ou chave de API

Instale Python 3.12 e [baixe o ZIP](https://github.com/Rybarck/lilypad-preview/archive/refs/heads/main.zip). Extraia a pasta e abra o terminal nela.

**Windows (PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m nexus.studio
```

**macOS ou Linux**

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m nexus.studio
```

1. Abra [Arquivos](http://127.0.0.1:8765/fontes) e adicione os três arquivos Markdown de `examples/reembolso`.
2. Abra o [Atlas](http://127.0.0.1:8765/mapa). O guia cita Reembolsos, que cita Prazos. Explore as duas ligações.
3. Para encerrar, pressione Ctrl+C no terminal. Para voltar, repita o último comando de inicialização.

## Chat com IA, PDF e DOCX

Pare o servidor e instale os extras no mesmo ambiente. No macOS e Linux, substitua o executável abaixo por `.venv/bin/python`.

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[conversation,files,chatgpt,knowledge-linking,local-embeddings]"
```

Reinicie o servidor, abra o [chat](http://127.0.0.1:8765/) e conecte um provedor disponível na interface. O primeiro uso pode baixar modelos de embeddings. Experimente perguntar **“Como peço reembolso de viagem?”**. O vídeo usa uma animação com dados fictícios. A resposta real depende do modelo e das fontes disponíveis.

Use apenas dados sintéticos ou autorizados e não sensíveis. O armazenamento local não é criptografado. O provedor pode receber perguntas e trechos dos arquivos e gerar custos. Mantenha o servidor restrito ao seu computador.

## Documentação técnica do NEXUS

NEXUS é um projeto experimental Python-first para recuperação de conhecimento organizacional com evidências rastreáveis. O laboratório offline possui buscas lexicais; há também um experimento opt-in com Ollama local para extração estruturada, busca vetorial/híbrida e resposta com referências. Knowledge Atlas autorizado e ProcessRAG completo ainda estão pendentes.


## Quickstart local

O Studio aceita fontes e anexos `.pdf`, `.docx`, `.txt`, `.md`, `.csv` e `.tsv`. PDF e DOCX requerem os pacotes opcionais `pypdf==6.21.4` e `python-docx==1.2.0`; instale com `python -m pip install -e ".[files]"` no Python usado para iniciar o app. O runtime local do Codex pode já incluí-los. Arquivos de texto devem ser UTF-8.

Cada arquivo pode ter até 5 MB e produzir até 200.000 bytes de texto; anexos temporários têm limite de 100.000 bytes de texto somados por turno. PDFs estão limitados a 100 páginas; PDFs sem camada de texto precisam de OCR, que não está implementado. DOCX extrai parágrafos e tabelas do corpo; imagens, cabeçalhos e formatação podem ser omitidos. A base armazena somente o texto extraído, em texto simples: offsets e hashes referem-se a ele, não ao arquivo original ou à página. Inspecione a fonte original quando a fidelidade for necessária.

Requisitos: Python 3.12 ou superior. O `LocalLab` lexical em Python funciona sem serviços ou credenciais externos. No Studio, Codex Legacy ou ChatGPT fornecem a geração; os embeddings multilíngues são executados localmente. Para o agente conversacional, instale a dependência opcional LangGraph no mesmo Python usado pelo Studio. Com o runtime do Codex, no PowerShell:

```powershell
& "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" -m pip install --target .dev-deps-langgraph langgraph==1.2.24 langgraph-checkpoint-sqlite==3.1.3
```

O inicializador inclui essa pasta quando ela existe. Alternativamente, instale o extra `conversation` em seu ambiente Python. Na raiz do projeto, inicie o Studio com:

```powershell
.\start-studio.cmd
```

O inicializador procura o runtime local do Codex e depois Python no PATH. Para mudar a porta use `.\start-studio.cmd --port 8766`. Se já tiver Python no PATH, o comando equivalente é:

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
python -m nexus.studio
```

O laboratório experimental está em [Lab](http://127.0.0.1:8765/lab). Use apenas documentos de teste.

No chat, use **Fontes** na barra lateral para adicionar arquivos ou carregar **dados de exemplo**: documentos fictícios de uma empresa, que substituem as fontes atuais após confirmação. O seletor junto ao campo de mensagem permite carregar o catálogo OpenRouter e escolher modelos de chat e embeddings; modelos Ollama continuam configurados na inicialização. O link **Laboratório** mantém disponíveis as buscas e a inspeção detalhada de evidências.

Para remover um documento do workspace, abra **Fontes**, clique em **Excluir** ao lado do arquivo e confirme. A mudança é persistida e invalida respostas anteriores derivadas das fontes; o arquivo original no computador não é apagado. O texto pode continuar em históricos antigos, backups ou páginas livres do SQLite, portanto a operação não é apagamento forense.

O ícone de lápis abre a edição na própria mensagem. Cancelar preserva a conversa; ao enviar a edição, o Studio cria uma ramificação sem alterar o histórico original. Quando a mensagem usou anexos temporários, eles precisam ser anexados novamente.

O sapo aparece apenas ao lado da resposta mais recente, acompanha os eventos reais de espera e busca, anima a conclusão e reage ao movimento do ponteiro. Se WebGL não estiver disponível, aparece uma versão vetorial simples, sem reação ao ponteiro. A preferência de movimento reduzido é respeitada. O recurso já acompanha o pacote local; para reconstruí-lo a partir do componente fornecido, execute `npm ci` e `npm run build` em `tools/frog-build`. O Three.js é distribuído sob a licença em `tools/frog-build/THREE-LICENSE.txt`.

A página inicial é o chat, com **Arquivos** na barra lateral e seleção de modelos junto ao campo de mensagem. As páginas de fontes e do Atlas também podem ser abertas diretamente em `/fontes` e `/mapa`; recarregar mantém a página atual. Conversas e checkpoints do LangGraph são persistidos em `.nexus-data/` no diretório de inicialização, em texto não criptografado. As fontes são persistidas no mesmo banco local, em texto não criptografado, e restauradas após reiniciar. Mudanças efetivas nas fontes invalidam conservadoramente respostas anteriores; reabrir o Studio ou carregar novamente fontes idênticas preserva as respostas atuais. Respostas de versões anteriores à persistência não podem ser restauradas automaticamente porque suas fontes não foram guardadas. Respostas invalidadas permanecem no banco até a exclusão da conversa. Conversa direta recebe deltas reais do provider; respostas com fontes aparecem depois da validação de referências. Interrupção é cooperativa e pode aguardar o timeout da chamada em andamento. Até três arquivos suportados podem ser anexados a um turno, com até 100 KB de texto extraído no total. Eles não entram na base do workspace, mas trechos citados e respostas podem persistir no histórico e nos checkpoints; o provider recebe o texto quando usado. O Studio ainda não implementa login, isolamento multiusuário, ACL ou revogação coordenada: use somente dados autorizados e não sensíveis.

Em macOS/Linux, use `PYTHONPATH=src python3 -m nexus.studio`. Alternativamente, se o ambiente de build estiver instalado, instale com `python -m pip install -e .` e execute `python -m nexus.studio`. O build exige a versão de setuptools especificada em `pyproject.toml`; esse caminho pode precisar de acesso à rede e não foi validado nesta etapa.

Execute os testes offline em PowerShell:

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
python -m unittest discover -s tests/unit -v
```

Se `python` não estiver no PATH, substitua-o pelo caminho do Python 3.12+. Limites: 20 documentos, 200.000 bytes de texto extraído por documento, 1.000.000 bytes de texto no total e 1.000 caracteres por consulta. São textos fornecidos pelo usuário; o sistema não executa instruções presentes neles. A busca oferece sobreposição de termos distintos e BM25 por trecho (`k1=1.2`, `b=0.75`), com correspondência lexical exata, sem embeddings ou garantia de completude. Cada resultado contém trecho, revisão, offsets Unicode `[start, end)`, hash e termos correspondentes. A latência mostrada é a execução real da busca local, não um benchmark.

A extração reconhece apenas frases simples com `requer`, `exige` ou `requires`. Ela descarta determinados padrões ambíguos, condicionais, negativos e alternativos; é incompleta e pode errar. Um candidato `REQUIRES` não é política validada, processo descoberto nem comprovação de suporte semântico. A análise do workspace examina no máximo 1.000 sentenças e retorna até 100 relações; informa quando atinge um limite.

Para explorar candidatos conectados em Python sobre um corpus integralmente pré-autorizado e não sensível:

```python
from nexus.local_lab import LocalLab

lab = LocalLab()
lab.load_demo()
result = lab.search_requirement_neighbors("conta corporativa", limit=20, max_hops=2)
print(result)
```

A busca usa até 20 trechos lexicais como sementes e segue rótulos exatamente iguais em ambas as direções; informa truncamento e preserva spans. Igualdade textual não comprova identidade ou suporte, e a extração limitada pode omitir relações. Esta API não aplica ACL nem constitui ProcessRAG; não está exposta no Studio.

O parser Python `nexus.ingestion.text.parse_utf8` aceita até 5.000.000 bytes e gera no máximo 10.000 trechos por padrão. Se o limite de trechos for excedido, retorna `ValueError` sem resultado parcial; o host pode configurar `max_chunks` e `max_chunk_chars` conforme seu orçamento. O parser não faz autorização.

Para pontuar evidências previamente salvas contra um gold separado, veja o [avaliador offline](src/nexus/evaluation/README.md). Ele calcula precisão, recall e F1 por IDs exatos e exporta JSON/CSV; não executa retrieval nem constitui o EnterpriseBench completo.

**Segurança:** o laboratório é um processo local de usuário único, sem autenticação, ACL, isolamento de tenant, persistência segura ou revogação. Roda apenas em `127.0.0.1` e usa verificações de origem, host e token contra requisições web indevidas; isso não o protege de outros processos ou usuários locais. Use apenas dados sintéticos ou não sensíveis e não exponha o servidor em rede. Importação de documentos próprios pressupõe autorização do usuário e ambiente apropriado.

## Estado e documentação

O guia visual reutilizável do Studio está em [skills/nexus-design/SKILL.md](skills/nexus-design/SKILL.md), com a referência de design fornecida em `skills/nexus-design/references/`. Ele documenta a direção visual do chat; a descoberta automática de skills depende da configuração do ambiente Codex.

### OpenRouter no Studio

No chat, abra o seletor de modelos junto ao campo de mensagem. Cole sua chave na seção OpenRouter e escolha **Validar e carregar**; depois selecione separadamente o modelo de chat e o de embeddings. Também é possível iniciar diretamente no modo OpenRouter:

```powershell
.\start-studio.cmd --provider openrouter
```

A interface envia a chave ao backend local, que a usa para autenticar as chamadas ao OpenRouter, valida a conexão carregando os catálogos e a mantém em memória até o Studio ser encerrado. A chave não é devolvida à interface nem gravada em disco. Depois carregue a demo sintética e faça uma busca vetorial ou híbrida ou gere uma resposta. Para configurar pelo host, defina `OPENROUTER_API_KEY` no ambiente; com ela, também é possível iniciar com `--provider openrouter --chat-model ID --embedding-model ID` para pré-selecionar modelos. O modelo de chat precisa suportar saída estruturada para respostas com citações. Consulte os catálogos e compatibilidade no [OpenRouter](https://openrouter.ai/docs/api/api-reference/models/list-all-models-and-their-properties).

Consultas e conteúdo são enviados ao OpenRouter e podem gerar custos. Use apenas conteúdo não sensível e autorizado: o Studio não possui ACL, autenticação multiusuário ou teto cumulativo de custo. Uma chave configurada pela interface vale para toda a instância local e precisa ser inserida novamente após reiniciar o servidor. Testes automatizados usam respostas simuladas; sem credencial disponível, não houve chamada real ao serviço.

### Experimento de IA com Ollama

Este fluxo usa somente os documentos sintéticos Axiom. Instale e inicie o Ollama separadamente e disponibilize nele um modelo de chat compatível com JSON schema e um modelo de embeddings. O projeto não baixa modelos automaticamente; confirme que a configuração do servidor usa modelos locais, pois um servidor local pode encaminhar chamadas externamente.

No PowerShell, selecione nomes de modelos já instalados:

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
python examples/ollama_semantic_demo.py --chat-model SEU_MODELO_CHAT --embedding-model SEU_MODELO_EMBEDDING
```

Opcionalmente, forneça `--extraction-model` e `--question`. O exemplo envia o corpus sintético ao Ollama, extrai candidatos com citações, cria embeddings em memória e gera uma resposta com referências verificadas. O schema e as citações são validados, mas isso não prova que uma afirmação é sustentada. O fluxo não implementa ACL, não é ProcessRAG e não deve receber dados protegidos. Os testes automatizados usam doubles; nenhum modelo real foi executado nesta etapa. Veja [ADR 014](docs/adr/014-semantic-ai-experiment.md).

Para habilitar a busca vetorial, híbrida e a resposta com evidências no Studio, inicie-o informando ambos os modelos já instalados:

```powershell
.\start-studio.cmd --ollama-chat-model SEU_MODELO_CHAT --ollama-embedding-model SEU_MODELO_EMBEDDING
```

Carregue a demo sintética, escolha **Vetorial (Ollama)** ou **Híbrida (Ollama)** e consulte; o botão **Gerar resposta com evidências** chama também o modelo de chat. O índice é construído sob demanda e descartado quando as fontes mudam. O conteúdo do workspace e a consulta são enviados ao Ollama configurado. Confira se ele não encaminha chamadas a serviço externo e use somente corpus não sensível autorizado. Essa integração foi testada com provider simulado, não com modelo real.

Há também um protótipo de busca lexical interna que filtra tenant e escopos antes do ranking e invalida resultados quando a política muda durante o cálculo. Ele é restrito ao host confiável, não está ligado ao Studio e ainda não coordena a divulgação com revogação; consulte [ADR 013](docs/adr/013-internal-filtered-search.md).

O Studio implementa fontes, duas buscas lexicais, comparação exploratória, extração textual limitada de candidatos e inspeção de evidências. A comparação usa a mesma consulta, corpus e limite; tempos individuais não medem qualidade e não são benchmark. O experimento Python com Ollama acrescenta embeddings e síntese com referências, sob as limitações acima. Navegação autorizada do Atlas, ProcessRAG, avaliação comparativa com gold e EnterpriseBench executável estão pendentes. Consulte [estado de desenvolvimento](DEVELOPMENT_STATUS.md), [arquitetura](docs/ARCHITECTURE.md), [roadmap](context/10_ROADMAP.md), [Studio](context/09_STUDIO_AND_RELEASE.md), [benchmark](docs/BENCHMARK.md) e [problemas conhecidos](KNOWN_ISSUES.md). As instruções compartilhadas estão em [AGENTS.md](AGENTS.md).

Já existe um primeiro construtor **interno** de grafo candidato, sem navegação autorizada. Para executá-lo exclusivamente sobre a demo sintética, no PowerShell com Python 3.12+ no PATH:

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
python examples/build_synthetic_atlas.py
```

Se `python` não estiver no PATH e o runtime do Codex estiver disponível, substitua o último comando por:

```powershell
& "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" examples/build_synthetic_atlas.py
```

O script imprime candidatos extraídos e seus trechos originais. O grafo completo contém dados de todas as fontes do snapshot e não implementa ACL: não usar com dados protegidos nem expor a clientes ou ao Studio. A extração limitada não demonstra compreensão geral de processos.

## Sign in with ChatGPT no Studio

O Studio tem uma integração local, em Python, com o fluxo oficial **Continue with ChatGPT**. Ela autentica pela autorização OAuth pública e só habilita inferência quando a conta também concede `chatgpt.tokens.use.direct`. Nenhuma chave da API é necessária para esse fluxo; o uso consome a disponibilidade da assinatura ChatGPT elegível e pode ser limitado pela OpenAI.

Instale as dependências opcionais em um ambiente Python 3.12+ com backend de credenciais do sistema operacional disponível:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[chatgpt,conversation]"
$env:NEXUS_PYTHON = (Resolve-Path .venv\Scripts\python.exe).Path
.\start-studio.cmd
```

No Studio, abra **Provedores de IA**, escolha **Continue with ChatGPT**, aprove a autorização no site oficial, atualize a lista de modelos e selecione um modelo. O primeiro uso da assinatura mostra a confirmação de que as chamadas consomem a disponibilidade do plano. O link **Manage usage** abre as configurações oficiais de uso. O teste de conexão envia uma solicitação real somente depois que a caixa de consentimento for marcada.

Os tokens OAuth são cifrados com AES-GCM em `.nexus-data/chatgpt-credentials.sqlite3`; a chave de cifragem fica no keychain/credential manager do sistema, por meio de `keyring`. Se não houver um backend seguro, a integração fica indisponível; não há fallback em texto simples. A desconexão tenta revogar a sessão no serviço e sempre remove localmente os tokens, mesmo se a confirmação remota falhar. Nome, email e identificador do perfil podem continuar na base para a interface identificar a conta desconectada.

Mensagens, anexos e trechos recuperados podem ser enviados à OpenAI como contexto das respostas; use somente conteúdo autorizado e não sensível. O Studio local não implementa ACL nem isolamento entre usuários.

O adaptador implementa streaming de texto e saída estruturada pelo Responses API. Pesquisa lexical no corpus pode ser usada sem embeddings; busca vetorial requer um provider de embeddings configurado separadamente. O catálogo expõe apenas os modelos listados para a conta e não inventa capacidades ausentes nos metadados. O endpoint não fornece totais de uso da assinatura para exibição, então o Studio mostra somente o link oficial. Consulte [guia de Sign in with ChatGPT](docs/chatgpt-sign-in.md) para arquitetura, limitações, segurança e verificação manual. Testes automatizados simulam serviços remotos; eles não validam uma conta OAuth ou inferência ao vivo.


### Exploração procedural local experimental

Execute `PYTHONPATH=src python examples/local_procedural_retrieval.py` para gerar JSON com baseline lexical, requisitos candidatos, evidências e lacunas sobre textos sintéticos. No PowerShell, use `$env:PYTHONPATH = "src"` antes do comando Python. A API não avalia conflitos ou completude, nem implementa autorização; use apenas corpus integralmente autorizado e não sensível.

## Projetos locais

No Lilypad, selecione o projeto na barra lateral ou use **＋** para criar outro. Cada projeto mantém suas próprias conversas, fontes e mapa. As conversas e fontes anteriores permanecem em **Projeto inicial**. A seleção é individual por aba; os dados são persistidos localmente. Para excluir um projeto criado por você, abra suas opções no menu e confirme a exclusão das fontes e conversas. O projeto inicial é protegido. Projetos organizam o conteúdo, mas não são uma barreira de segurança multiusuário. Veja [ADR 030](docs/adr/030-local-projects.md).

Na página **Fontes**, os documentos aparecem em grade por padrão; use os controles ao lado da contagem para alternar para lista. É possível selecionar arquivos pelos botões ou arrastá-los para a página de fontes. Os mesmos limites e formatos de importação se aplicam às duas formas de envio.

Na interface de chat, avisos de geração aparecem acima do campo de mensagem; as respostas apresentam os arquivos citados ao final, com acesso a um visualizador lateral. Trechos, afirmações relacionadas e detalhes de proveniência permanecem acessíveis nos cartões de evidência. A exibição do nome da fonte não comprova, por si só, o suporte semântico da afirmação.

O visualizador lateral mostra o texto extraído das fontes do projeto atual (PDF, DOCX, TXT, Markdown, CSV e TSV), sem reproduzir a formatação original. Trechos são destacados quando os offsets e o texto coincidem. Para anexos temporários, apenas os trechos preservados na resposta estão disponíveis.
# Ligações automáticas no Atlas (experimental)

Instale os extras `knowledge-linking` e `local-embeddings` no Python usado para
iniciar o Studio, por exemplo `python -m pip install -e ".[knowledge-linking,local-embeddings]"`.
Conecte Codex Legacy ou ChatGPT e selecione o modelo de chat. O modelo de
embeddings roda localmente e é baixado na primeira utilização; não exige conta
adicional. A extração envia o conteúdo ao provider de chat escolhido. Use apenas
dados sintéticos ou não sensíveis autorizados. O corpus já salvo continua acessível.
O Studio organiza fontes em segundo plano e exibe o estado da fila. O Atlas e a
navegação permanecem disponíveis; o chat aguarda a conclusão quando compartilha
o provider com a indexação. Pendências são retomadas após reiniciar o Studio.
Consulte [ADR 039](docs/adr/039-local-automatic-linking.md) para os limites,
comandos de pastas e teste opt-in.
