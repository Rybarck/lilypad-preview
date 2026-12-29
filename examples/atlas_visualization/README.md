# Amostras para visualizar o Atlas

Os três arquivos são sintéticos e não contêm dados pessoais reais. No Studio, abra **Fontes → Adicionar arquivos** e importe os arquivos desta pasta. Depois abra o Atlas.

O modo **Neural** mostra os mesmos itens e relações do Atlas em 2D, organizados em grupos conectados, sem camadas. O layout é uma organização visual, não indica sequência de processo ou direção de uma relação. Arraste o fundo para deslocar o mapa e use a roda para aproximar. Os nós não podem ser arrastados; a lista lateral continua disponível para seleção e inspeção. As curvas e ondulações são apenas uma forma de desenhar as relações existentes. Algumas conexões brilham por toda a extensão: esses pulsos ambientes são ilustrativos, não indicam consultas reais; a integração com eventos de retrieval ainda não existe. Para limitar o custo e a poluição visual, até 120 relações recebem pulsos ambientes; a preferência de movimento reduzido desativa animações. O layout usa até 60 iterações para grafos de até 500 nós e 2.000 relações; acima desses limites usa a distribuição inicial, sem refinamento. WebGL é necessário; se estiver indisponível, use os demais modos. O desempenho do Neural ainda não foi validado em grafos grandes.

Para reconstruir o arquivo distribuído, execute `npm ci` e `npm run build:neural` em `tools/frog-build`. O bundle usa `3d-force-graph` e `d3-force-3d` com versões fixadas no lockfile.

- `curriculo_sintetico.md`: currículo fictício sem frases reconhecidas pelo extrator; deve aparecer como documento isolado.
- `processo_acesso_sintetico.md`: duas relações textuais candidatas, para conferir entidades, conexões e evidências.
- `nota_independente_sintetica.md`: documento sem relações, separado do processo.

O Atlas lista todos os documentos do workspace. Uma relação só aparece quando a frase de origem corresponde à gramática textual limitada do extrator. Importe arquivos de exemplo em um workspace de teste: a seleção **Usar dados de exemplo** substitui as fontes atuais.

No Atlas, selecione **Constelação** para visualizar os mesmos nós e relações em comunidades coloridas sobre fundo branco, com repulsão, atração e movimento contínuo suave. Os grupos se reorganizam livremente pelas conexões e nós com mais vizinhos aparecem maiores. É possível arrastar os nós, pausar ou ajustar a simulação em **Física e grupos**. O movimento contínuo respeita a preferência de movimento reduzido, e a simulação é limitada a 1.000 nós; os modos Universo e Foco continuam disponíveis.

Os contornos Bubble Sets usam a biblioteca `bubblesets-js` 2.3.4, também usada pelo plugin do G6. Comunidades grandes são divididas espacialmente em contornos menores, calculados em segundo plano. O cálculo cobre até 1.024 nós visíveis e 128 contornos por atualização; o Atlas avisa quando o limite é atingido. As posições são atualizadas periodicamente durante a movimentação.
