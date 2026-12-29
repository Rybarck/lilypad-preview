# Base inicial NEXUS

Esta fundação contém contratos Python, parser e documentos de arquitetura. Há também um laboratório local efêmero com busca lexical, descrito no [README](README.md); ele não implementa autenticação, autorização, Atlas, retrieval procedural ou benchmark. Para o contexto original, consulte o `AGENTS.md` e a pasta `context/` na raiz do repositório.

- [Arquitetura e diagramas](docs/ARCHITECTURE.md)
- [Pesquisa e hipóteses](docs/RESEARCH.md)
- [Benchmark e plano de desenvolvimento paralelo](docs/BENCHMARK.md)
- [Decisões arquiteturais](docs/adr/)
- Contratos iniciais em `src/nexus/core/` e testes em `tests/unit/`.

Ambiente observado: Python 3.12.14. Não há dependências de runtime. Para executar testes offline na raiz do repositório no PowerShell, com Python 3.12 disponível:

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
python -m unittest discover -s tests/unit -v
```

`python` pode ser o caminho completo ao interpretador. Nenhum teste de produção, instalação, integração, segurança operacional ou benchmark decorre apenas de passar os testes dos contratos. Não utilizar dados privados até existirem adaptadores de autorização, isolamento e persistência segura efetivamente implementados e testados.

## Lacunas dos contratos

Os tipos são um ponto inicial, ainda não contratos definitivos: não validam semanticamente suporte, conteúdo e hash contra documentos, autenticação, permissões, tenant ou consistência de snapshots. A publicação coordenada com revogação é apenas uma interface. Ainda faltam contratos concretos para documento/revisão, condições e conectivos AND/OR em processos, vigência e autoridade, identidades e resolução de entidades, medição/enforcement de orçamento, versões de snapshots e serialização estável. `branch_id` e `condition_id` identificam referências, mas não implementam a semântica das alternativas. O integrador precisa definir esses pontos e revisar os tipos antes de congelá-los para G0.

## Ingestão textual parcial

```python
from nexus.ingestion.text import parse_utf8
parsed = parse_utf8('Aprovação necessária'.encode('utf-8'), revision_id='rev-1')
print([(c.text, c.evidence.start, c.evidence.end) for c in parsed.chunks])
```

Forneça bytes previamente autorizados. O parser não lê arquivos, não autentica usuários, não aplica ACL e não extrai processos. 
exus.core.documents permite verificar cada span e hash contra uma revisão, sem validar suporte semântico.
