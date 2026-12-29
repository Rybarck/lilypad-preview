# Lilypad • Filme de apresentação

25 segundos, 1920 × 1080, 60 fps, H.264 e áudio AAC estéreo. A animação recria o painel em escala ampliada. O sapinho é renderizado pelo módulo 3D do Studio. A trilha é instrumental e original.

| Tempo | Ação |
| --- | --- |
| 0–2,5 s | O sapinho aparece sobre ondas suaves. “Converse com seus arquivos.” |
| 2,5–8 s | A câmera acompanha a digitação de “Como peço reembolso de viagem?” e o clique na seta de envio. |
| 8–11,5 s | O sapinho pensa enquanto o painel localiza três fontes. |
| 11,5–17,5 s | Os mesmos arquivos se afastam. Linhas ligam o guia à política de reembolso e a política à tabela de prazos. |
| 17,5–22 s | O sapinho salta. A resposta reúne a ação e o prazo e exibe as fontes. |
| 22–25 s | Assinatura Lilypad. “Veja de onde vem cada resposta.” |

## Exemplo ficcional

O Guia de viagens instrui a guardar os recibos e cita Reembolsos. Esse documento orienta a enviar os recibos pelo portal e remete a Prazos. A tabela fixa o limite de cinco dias úteis após a viagem. São trechos criados para o roteiro. O filme não registra uma consulta real nem executa um reembolso.

## Reprodução local

No Windows x64, com Node 26, Chrome e o repositório completo, execute nesta pasta:

    npm ci
    npm run frog
    npm run preview
    npm run render

O script frog.cjs usa ../src/nexus/studio/frog.js para gerar uma sequência transparente com relógio controlado. O script film.cjs contém textos, movimentos de câmera, composição e exportação. A faixa music-*.wav precisa estar na pasta. O render ajusta o andamento da faixa e corta a cauda silenciosa. A prévia é uma seleção de quadros em preview.jpg. Nenhuma credencial é necessária.
