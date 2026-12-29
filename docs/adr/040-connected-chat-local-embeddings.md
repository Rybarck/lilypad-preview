# ADR 040 — Providers conectados e embeddings locais

O Studio usa o provider de chat selecionado e já conectado, incluindo Codex
Legacy e ChatGPT, para extração e síntese. Nessas duas rotas, gera embeddings na
CPU local com FastEmbed 0.9.1 e o modelo pré-treinado multilíngue
`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384 dimensões).
Não é necessário conectar uma conta adicional para vetores. Os providers Ollama
e OpenRouter continuam disponíveis e podem usar seus próprios embeddings.

As bibliotecas ficam separadas dos contratos do núcleo; o modelo é carregado
sob demanda, primeiro do cache local e, se indisponível, baixado uma vez para
`.nexus-data/embedding-models`. A geração de embeddings não envia documentos ao
host de modelos. O provider de chat escolhido ainda recebe o texto necessário
para extração e resposta, dentro dos limites e autorizações da sessão.

LightRAG copia sua configuração ao iniciar; os callbacks usam funções de fechamento
para não copiar locks, conexões ou sessões ONNX. Trocar o modelo de embeddings
provoca reconstrução pela identidade registrada no índice. A qualidade semântica
e a integração de contas reais não foram avaliadas; testes locais exercitam o
LightRAG e o modelo de embeddings reais com respostas sintéticas de chat.
