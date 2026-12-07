# Evaluation protocol
Use identical frozen repository snapshots, tasks, model and reasoning settings across baseline and memory-assisted runs. Start with login library migration, historical regression and conflicting ADR tasks. Repeat runs independently. Record input/output/cached tokens, memory construction cost, tool calls, test success, stale context and source accuracy. Do not infer token savings from character counts or claim results before running experiments.

## Um ano de desenvolvimento fictício

O sistema de exemplo cobre janeiro a dezembro de 2025. O arquivo [ano-ficticio.json](ano-ficticio.json) preserva os 23 eventos originais de login, produtos, clientes e vendas, incluindo materiais de exportação, legado, treinamento e relatórios que podem disputar posições na busca. Cada evento tem data, fonte e, quando aplicável, referência ao registro substituído.

### Como rodar

Para reproduzir a rodada sem Docker, use o ambiente Python do projeto e três terminais. No primeiro, com Node.js instalado, prepare um diretório novo para o banco local.

```powershell
$benchDir = Join-Path ([IO.Path]::GetTempPath()) ('memory-engine-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $benchDir | Out-Null
Set-Location $benchDir
npm.cmd install @electric-sql/pglite @electric-sql/pglite-socket @electric-sql/pglite-pgvector
.\node_modules\.bin\pglite-server.cmd -d ./benchmark-db -p 55443 -h 127.0.0.1 -e @electric-sql/pglite-pgvector:vector -m 5
```

No segundo terminal, na raiz do projeto, aplique a migration e inicie a API.

```powershell
$env:DATABASE_URL='postgresql+psycopg://postgres@127.0.0.1:55443/postgres?sslmode=disable'
$env:MEMORY_API_KEYS='{"expanded-a":"expanded-a","expanded-b":"expanded-b"}'
$env:MEMORY_EMBEDDING_PROVIDER='none'
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m uvicorn memory_engine.interfaces.api:app --host 127.0.0.1 --port 58043
```

No terceiro terminal, execute os testes e o benchmark.

```powershell
$env:MEMORY_TEST_URL='http://127.0.0.1:58043'
$env:MEMORY_TEST_KEY='expanded-a'
$env:MEMORY_TEST_OTHER_KEY='expanded-b'
Invoke-RestMethod "$env:MEMORY_TEST_URL/health"
.\.venv\Scripts\python -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python -X utf8 benchmarks/ano_ficticio.py --mcp --strict
```

Cada execução imprime um namespace novo e o deixa disponível no banco. O runner registra os eventos pela API em ordem cronológica. Em seguida, verifica conteúdo, fontes, vínculo de substituição e estado pelo histórico. Uma segunda chave usa o mesmo namespace e registra uma regra conflitante de 72 horas. O teste bloqueia leitura e substituição entre tenants e inspeciona os resultados cegos para detectar a fonte alheia.

O runner envia a pergunta literal com limite de três resultados, sem entidade, tags ou pistas do gabarito. Em perguntas históricas usa apenas `history=true`. Um caso positivo exige todas as fontes esperadas entre as três primeiras. Um negativo exige resultado vazio. `--strict` retorna 1 se alguma pergunta falhar. As assertivas de integridade e isolamento sempre são obrigatórias.

### Linha de base histórica com 23 eventos no Windows

PGlite e pgvector em um diretório de banco exclusivo para o benchmark, PostgreSQL via protocolo TCP local em 55442 e Uvicorn em 58042, com `MEMORY_EMBEDDING_PROVIDER=none`. A API usou duas chaves sintéticas mapeadas para tenants distintos. Executei `python -m alembic upgrade head` antes de subir a API e `/health` respondeu `ok`. O Docker Engine ficou fora desta rodada.

```text
6 passed in 2.48s
Namespace: benchmark-ano-f0e5685df942
Estado/histórico/isolamento: OK (23 eventos, 8 entidades)
HTTP Q01: FALHA esperado=['L05'] obtido=[]
HTTP Q02: FALHA esperado=['L03', 'L04'] obtido=[]
HTTP Q03: FALHA esperado=['P02'] obtido=[]
HTTP Q04: FALHA esperado=['C02'] obtido=[]
HTTP Q05: FALHA esperado=['V05'] obtido=[]
HTTP Q06: FALHA esperado=['V04'] obtido=[]
HTTP Q07: FALHA esperado=['P05'] obtido=[]
HTTP Q08: OK esperado=['C04'] obtido=['C04']
HTTP Q09: OK esperado=[] obtido=[]
HTTP Q10: OK esperado=[] obtido=[]
HTTP Q11: OK esperado=['V05'] obtido=['V05']
HTTP: cobertura completa@3 2/9; negativos 2/2
MCP Q01: FALHA esperado=['L05'] obtido=[]
MCP Q02: FALHA esperado=['L03', 'L04'] obtido=[]
MCP Q03: FALHA esperado=['P02'] obtido=[]
MCP Q04: FALHA esperado=['C02'] obtido=[]
MCP Q05: FALHA esperado=['V05'] obtido=[]
MCP Q06: FALHA esperado=['V04'] obtido=[]
MCP Q07: FALHA esperado=['P05'] obtido=[]
MCP Q08: OK esperado=['C04'] obtido=['C04']
MCP Q09: OK esperado=[] obtido=[]
MCP Q10: OK esperado=[] obtido=[]
MCP Q11: OK esperado=['V05'] obtido=['V05']
MCP: cobertura completa@3 2/9; negativos 2/2
```

A busca lexical atual usa configuração `simple` e `plainto_tsquery`, que combina as palavras da consulta com AND. Perguntas completas introduzem palavras comuns e flexões ausentes nos registros. Isso explica os resultados vazios desta rodada. Os dois positivos encontrados são controles por palavras-chave. Os dois negativos retornaram vazios, mas isso sozinho não comprova capacidade de distinguir assunto desconhecido de uma pergunta válida.

As datas de 2025 fazem parte do conteúdo sintético. Os timestamps de gravação e vigência são atribuídos na carga. A API atual permite histórico e leitura do estado vigente, mas não oferece consulta estruturada por data de referência. Para conferir uma política válida em julho de 2025, leia o histórico de vendas e compare as datas documentadas nas fontes V02 e V05.

### Perguntas para usar no Codex

Use o [gabarito em português](perguntas.json) para conferência após a tentativa. Para testar a busca bruta via MCP, envie os campos `query` e `history` de cada caso com `limit=3`. Para testar um agente, passe apenas a pergunta, peça os IDs das fontes e registre se ele reformulou a pergunta ou consultou o histórico. Isso mede o comportamento do agente com ferramentas e deve ser relatado à parte da busca literal. O teste automatizado usou o cliente MCP local sem mexer nas configurações do Codex.

Pergunta temporal adicional para a conferência manual: “Em outubro de 2025, até quando uma venda confirmada podia ser cancelada?” Gabarito: 48 horas, com devolução ao estoque (V02). A regra de 24 horas só aparece em novembro (V05).

## Rodada com 311 eventos

A [expansão](expansao.jsonl) acrescenta 288 eventos em 48 cadeias, uma por módulo em cada mês. Cada cadeia registra uma necessidade operacional, uma decisão, um incidente, o diagnóstico, a correção e a validação esperada. As referências conectam, por exemplo, a troca de operador à alçada de desconto, a mescla de clientes à versão fiscal registrada na venda e a compensação do vale ao pagamento dividido. Os cenários de exportação e retomada de sessão, preços entre lojas, foto de catálogo e formulários geram concorrência textual plausível. Cada evento tem uma fonte própria. Referências relacionadas aparecem no conteúdo. Vínculos de substituição consultáveis pelo histórico encerram incidentes corrigidos.

O runner lê as duas fixtures do repositório, sem aleatoriedade no conteúdo. A execução valida datas, unicidade, referências anteriores, cobertura dos 48 pares de mês e módulo e o histórico de todas as entidades após carregar pela API. A regra conflitante no segundo tenant é uma sonda adicional, fora dos 311. As 11 perguntas do [controle](perguntas.json) permanecem iguais. O [gabarito da expansão](perguntas-expansao.json) traz seis perguntas novas.

Rodei os comandos da seção **Como rodar** com banco PGlite em diretório separado e sem embeddings. A API retornou HTTP 200 no health e 6 testes passaram em 2,66 s. A saída HTTP abaixo também se repetiu pelo MCP stdio, caso a caso.

```text
Namespace: benchmark-ano-8641c07e11a7
Corpus: 23 originais + 288 novos em 48 pares mês/módulo
Estado/histórico/isolamento: OK (311 eventos, 56 entidades)
HTTP controle Q01: FALHA esperado=['L05'] obtido=[]
HTTP controle Q02: FALHA esperado=['L03', 'L04'] obtido=[]
HTTP controle Q03: FALHA esperado=['P02'] obtido=[]
HTTP controle Q04: FALHA esperado=['C02'] obtido=[]
HTTP controle Q05: FALHA esperado=['V05'] obtido=[]
HTTP controle Q06: FALHA esperado=['V04'] obtido=[]
HTTP controle Q07: FALHA esperado=['P05'] obtido=[]
HTTP controle Q08: OK esperado=['C04'] obtido=['C04']
HTTP controle Q09: OK esperado=[] obtido=[]
HTTP controle Q10: OK esperado=[] obtido=[]
HTTP controle Q11: OK esperado=['V05'] obtido=['V05']
HTTP controle: cobertura completa@3 2/9; negativos 2/2
HTTP expansão Q12: OK esperado=['EXP-clientes-mescla-05'] obtido=['EXP-clientes-mescla-05', 'EXP-clientes-notafiscal-05']
HTTP expansão Q13: FALHA esperado=['EXP-login-quiosque-05'] obtido=[]
HTTP expansão Q14: OK esperado=['EXP-login-acessivel-03'] obtido=['EXP-login-acessivel-03']
HTTP expansão Q15: OK esperado=['EXP-vendas-voucher-05'] obtido=['EXP-vendas-voucher-05']
HTTP expansão Q16: OK esperado=['EXP-produtos-kit-05'] obtido=['EXP-produtos-kit-05']
HTTP expansão Q17: OK esperado=[] obtido=[]
HTTP expansão: cobertura completa@3 4/5; negativos 1/1
```

O controle repetiu exatamente o resultado da rodada pequena. A expansão acertou quatro consultas por palavras-chave. A pergunta natural Q13 veio vazia e o modo estrito retornou código 1. Em Q12, a segunda fonte veio de outra cadeia com vocabulário parecido. A métrica exige a fonte esperada no top 3 e não mede a precisão de todas as posições. Nenhuma fonte do tenant de controle apareceu nos resultados.

Encerrei a API e o banco desta rodada após os testes. Os registros persistidos ficaram no diretório isolado do PGlite. Esta rodada usou o MCP por stdio. O comportamento de um agente dentro do Codex e o Docker Compose ficaram fora da execução.

A [comparação da sobreposição mínima](sobreposicao-minima.md) registra a rodada congelada, o conjunto inédito e o experimento local de embeddings.

A [rodada A/B de revisão](revisao-ab.md) compara o flag ligado e desligado no corpus congelado e documenta um suplemento separado com evidência causal declarada.

O [checkpoint da etapa 1](etapa1-evidencia.md) documenta os modos de evidência e o benchmark pareado.

O [checkpoint da etapa 2](etapa2-referencia.md) mede a expansão causal por referência exata e mostra a pergunta original com e sem evidência vinculada.

O [checkpoint da etapa 3](etapa3-hibrido.md) documenta o híbrido opcional, a separação da evidência, os fallbacks e o inventário da recuperação atual.

O [parecer sobre BM25](bm25-parecer.md) cobre a fórmula, a decisão de adoção e a comparação com o mesmo pool FTS.
