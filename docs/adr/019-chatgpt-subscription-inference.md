# ADR 019 — Sign in with ChatGPT e inferência pela assinatura

- Status: Aceito para o Studio local experimental
- Data: 2026-11-30

## Contexto

NEXUS já oferece providers de geração com contratos Python locais, mas não tinha autenticação OAuth oficial para a assinatura ChatGPT. O objetivo é habilitar inferência real para contas elegíveis sem confundir login com autorização de uso, sem enviar requisições por uma chave da API e sem trocar automaticamente para cobrança por API.

## Decisão

- Implementar em Python o fluxo público Sign in with ChatGPT: dynamic client registration, Authorization Code, PKCE S256, state/nonce, callback HTTP em `127.0.0.1`, troca de tokens e verificação criptográfica das claims do ID token.
- Solicitar `openid profile email offline_access resource.invoke chatgpt.tokens.use.direct`. Considerar a conta autenticada após validar identidade, mas somente permitir inferência quando o scope direto da assinatura estiver presente.
- Descobrir modelos com `GET /v1/models`, usando `slug` como identificador e exibindo apenas `visibility: list`. Enviar inferência a `POST /v1/responses` com OAuth bearer, `store: false` e `stream: true`; só concluir com `response.completed`.
- Guardar estado OAuth cifrado por AES-GCM em SQLite, com a chave no keychain/credential manager do sistema. Sem keychain seguro, desabilitar a integração; não gravar credenciais em texto simples.
- Manter embeddings separados. Se não houver provider de embeddings, a busca do Studio usa BM25 lexical e identifica essa estratégia. Falha ou ausência de autorização não troca de provider.
- Usar o provider de chat já adotado pelo Studio em vez de incorporar um runtime Node ou o código do DevKit.

## Alternativas descartadas

- Usar o DevKit como runtime: não é Python e seu código está sob a Sign-in with ChatGPT DevKit Noncommercial License v1.0; esta implementação independente não copia sua fonte.
- Extrair cookies ou reutilizar credenciais do Codex: não é mecanismo público autorizado.
- Usar embeddings ou inferência com chave da API como fallback: confundiria o consumo da assinatura com cobrança distinta.
- Guardar tokens em arquivo simples: recusado por risco de exposição local.

## Consequências e limites

- A lista de contas mostra apenas perfis com identidade validada; registros incompletos permanecem no armazenamento local, inclusive IDs de cliente emitidos, e continuam sujeitos ao limite de perfis.
- Uma conta pode estar conectada sem ter permitido uso de assinatura; nesse caso o Studio bloqueia inferência até novo consentimento.
- O catálogo e a autorização podem variar entre contas e podem expirar. A interface permite atualizar modelos e reconectar.
- Há suporte no adaptador atual para geração textual, streaming, instruções de sistema, histórico de mensagens enviado pelo cliente, JSON Schema e metadados de tokens retornados pela resposta. Não são expostos parâmetros de raciocínio, chamadas de ferramentas, async LangChain/LangGraph, capacidades por modelo ou totais de uso do plano.
- A implementação disponibiliza o provider na geração conversacional do Studio, mas o repositório ainda não possui integração de ponta a ponta com todas as operações futuras de Atlas, ProcessRAG e EnterpriseBench nem substituições de modelo por operação.
- Não há retry automático para 429/503: chamadas de inferência não são repetidas silenciosamente nem migram para cobrança diferente. O limite de uso pausa a operação com orientação para verificar configurações oficiais; erros transitórios preservam a sessão para nova tentativa explícita.
- O callback usa porta loopback aleatória e o Studio é um processo local. Docker/servidor remoto não é suportado por este fluxo porque o navegador precisa alcançar o callback no mesmo host de loopback.
- A desconexão tenta revogação remota, limpa localmente os tokens de qualquer forma e informa se a confirmação foi recebida. Metadados básicos do perfil desconectado permanecem para a interface.

## Fontes oficiais consultadas

- [SIWC sign-in](https://developers.openai.com/siwc/token-sharing-open-source/sign-in)
- [Perfis e sessões](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions)
- [Referência de tokens](https://developers.openai.com/siwc/token-sharing-open-source/token-reference)
- [Erros e recuperação](https://developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery)
- [Modelos e inferência](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)
- [Limitações da prévia](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)
- [Diretrizes de UX](https://developers.openai.com/siwc/ui-ux-guidelines)
- [DevKit e licença](https://github.com/openai/sign-in-with-chatgpt-devkit)
