# Memory Engine

**Memória de projeto para agentes de desenvolvimento, com histórico, estado vigente e fontes.**

Você abre um novo chat no Codex para corrigir a tela de login. O código mostra a biblioteca atual, mas a decisão de trocar de biblioteca e o incidente que motivou a troca ficaram em outra conversa. Uma busca por texto pode até trazer a recomendação antiga primeiro. O Memory Engine permite registrar a decisão e suas fontes, substituir a orientação sem apagar o passado e recuperar o contexto com indicação do que está vigente.

O MVP é um serviço local para memórias deliberadamente registradas: decisões, fatos e referências como ADRs, tickets e PRs. Fica fora do escopo capturar todos os chats, transformar ideias de brainstorming em fatos, inferir causa por similaridade ou operar como serviço de produção.

## Como funciona

| Fluxo | Comportamento |
|---|---|
| Registrar | Armazena entidade, conteúdo e referências no tenant e namespace da aplicação cliente. |
| Substituir | Preserva o registro anterior e sua proveniência no histórico. A consulta vigente exclui registros substituídos. |
| Montar contexto | Recupera candidatos dentro do escopo. Um vínculo causal exige referência exata ou relação tipada com evidência verificável. A resposta pode indicar ausência de evidência mesmo quando encontra a decisão. |
| Revisar | Uma revisão sob demanda pode retornar pistas identificadas e justificadas. Elas ajudam a investigar ou fazer brainstorming. Afirmações causais exigem a evidência explícita. |
| Dar feedback | Registra a avaliação de uma recuperação. A consolidação sob demanda produz um snapshot derivado que pode ser reconstruído. |

O núcleo Python separa domínio e casos de uso dos adapters. FastAPI expõe HTTP, uma ponte MCP local usa stdio e SQLAlchemy/Alembic conectam a aplicação ao PostgreSQL com pgvector. Logs de recuperação registram medidas operacionais e a exportação OpenTelemetry é opcional. Essa separação permite usar o serviço localmente e avaliar hospedagem depois. Codex, RIN e EaaS são consumidores planejados. A ponte MCP já foi exercitada diretamente por um cliente de teste.

Veja a [arquitetura](docs/ARCHITECTURE.md) e a [revisão sob demanda](docs/revisao-sob-demanda.md).

## Demonstração local

Com Docker Engine, Compose e PowerShell, inicie uma instância de desenvolvimento. Edite o arquivo de ambiente local com valores próprios e mantenha a API em loopback.

```powershell
if (!(Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
# Edit .env: replace development secrets before use.
docker compose config --quiet
docker compose up --build --wait
docker compose ps
docker compose logs -f api
```

Abra o Swagger em http://localhost:8000/docs ou consulte http://localhost:8000/health. Substitua o valor demonstrativo de Authorization pela chave configurada.

```powershell
$headers = @{ Authorization = 'Bearer local-dev-change-me' }
$base = 'http://localhost:8000/v1/scheduler'
$old = Invoke-RestMethod -Method Post -Uri "$base/memories" -Headers $headers -ContentType 'application/json' -Body (@{entity='login';kind='decision';content='Use library X';tags=@('auth');sources=@('ADR-001')} | ConvertTo-Json)
$new = Invoke-RestMethod -Method Post -Uri "$base/memories/$($old.id)/supersede" -Headers $headers -ContentType 'application/json' -Body (@{entity='login';kind='decision';content='Use library Y after refresh concurrency issue';tags=@('auth');sources=@('ADR-002','BUG-042')} | ConvertTo-Json)
$pack = Invoke-RestMethod -Method Post -Uri "$base/search" -Headers $headers -ContentType 'application/json' -Body (@{query='token refresh';entity='login'} | ConvertTo-Json)
$pack | ConvertTo-Json -Depth 10
Invoke-RestMethod -Uri "$base/history/login" -Headers $headers
Invoke-RestMethod -Method Post -Uri "$base/feedback" -Headers $headers -ContentType 'application/json' -Body (@{retrieval_id=$pack.retrieval_id;memory_id=$new.id;rating='helpful'} | ConvertTo-Json)
Invoke-RestMethod -Method Post -Uri "$base/consolidate/login" -Headers $headers
```

## Worker e telemetria opcionais
O perfil opcional `worker` ativa a varredura periódica de snapshots com `docker compose --profile worker up -d`. Para exportar traces, inicie o perfil `telemetry` com `docker compose --profile telemetry up -d`, defina `OTEL_EXPORTER_OTLP_ENDPOINT=http://collector:4318` no ambiente local e recrie a API. Os logs JSON de recuperação medem processamento e não contêm o texto das memórias. Ainda não há medição de tokens.

## Testes locais (Python 3.12 e uv)

Execute na raiz do projeto depois de iniciar a API. Use as duas chaves dos tenants de teste configurados no ambiente local. Os valores abaixo são ilustrativos.

```powershell
uv sync --locked --python 3.12 --extra dev
$env:MEMORY_TEST_URL='http://127.0.0.1:8000'
$env:MEMORY_TEST_KEY='local-dev-change-me'
$env:MEMORY_TEST_OTHER_KEY='local-test-second'
Invoke-RestMethod "$env:MEMORY_TEST_URL/health"
uv run --locked pytest -q
docker compose exec -T api alembic current
```

A suíte grava dados fictícios em novos namespaces. Sem URL de teste, o pytest executa os testes unitários e pula os testes HTTP e MCP.


## MCP, evidência e pistas

A ponte local é executada com `uv run --locked python -m memory_engine.interfaces.mcp_server`. Configure `MEMORY_API_URL`, `MEMORY_NAMESPACE` e `MEMORY_API_KEY` no ambiente do processo. Consulte a [configuração de exemplo](integrations/codex/config.example.toml). O teste de integração inicia a ponte em stdio e chama ferramentas sem alterar a configuração global do Codex.

Para inspecionar o fluxo, chame `memory_store`, `memory_supersede`, `context_build` e `memory_history`. A busca do exemplo HTTP mostra a decisão atual e o histórico apresenta as duas versões. Para testar suporte causal, use `include_review=true`, `evidence_mode="causal"` e os IDs de origem e destino já identificados no escopo. A mera presença de `BUG-042` em `sources` na demo é uma referência de proveniência. O [teste de evidência por referência](benchmarks/etapa2-referencia.md) reproduz a confirmação com uma nota explícita e a abstenção quando a fonte é insuficiente.

## Benchmark reproduzível

O corpus congelado tem 311 eventos sintéticos em 12 meses de login, produtos, clientes e vendas. As 31 perguntas de controle incluem 22 casos positivos e nove negativos. A consulta recebe a pergunta e o modo histórico quando aplicável. O gabarito exige todas as fontes esperadas e distingue candidato recuperado de afirmação sustentada.

| Experimento | Resultado observado |
|---|---|
| FTS vs. BM25 no mesmo pool | 16/22 controles positivos completos no top 3 para ambos. 3/9 negativos tiveram candidatos em ambos. |
| 14 perguntas novas de BM25 | 8/9 positivos completos no top 3 e 3/5 negativos com candidatos em ambos. Nos controles de evidência da comparação, houve 0/15 afirmações indevidamente sustentadas por modo. |
| Latência HTTP da comparação lexical | Mediana de 40,24 ms com FTS e 43,64 ms com BM25, 201 chamadas por modo. |
| BGE-M3 local, conjunto próprio | Lexical para híbrido: top 3 completo de 2/6 para 3/6, contexto final completo de 3/6 para 4/6 e negativos com candidatos em 2/4 nos dois modos. |

O FTS segue como padrão. BM25 é opt-in com `lexical_ranker="bm25"`. O modo `candidate_mode="hybrid"` acrescenta candidatos semânticos quando configurado. Sua pontuação serve à recuperação. O contrato de evidência continua exigindo fonte verificável.

Siga o [protocolo do benchmark](benchmarks/README.md) para iniciar banco e API isolados. Com as variáveis de teste configuradas, rode:

```powershell
uv run --locked python -X utf8 benchmarks/ano_ficticio.py --mcp --strict
uv run --locked python -X utf8 benchmarks/benchmark_bm25.py
```

O modo estrito retorna falha se houver qualquer erro de recuperação no gabarito. A comparação BM25 inclui [novas perguntas congeladas](benchmarks/perguntas-bm25.json), [resultados por pergunta](benchmarks/bm25-resultados.txt) e [comandos e parecer](benchmarks/bm25-parecer.md). O [checkpoint de embeddings](benchmarks/etapa3-hibrido.md) descreve como reproduzir a carga vetorial sintética.

A rodada de BM25 chegou à migração `0003` e passou 13 testes. As medições foram feitas em Windows com API local, MCP stdio e PGlite com pgvector. A inicialização do Compose com Docker Engine, o PostgreSQL nativo e o uso em uma sessão limpa do agente Codex seguem por verificar. As latências descrevem esse ambiente de teste.

## Próximos passos

Validar o fluxo em PostgreSQL nativo e depois em uma sessão isolada do Codex. Medir recuperação fora do corpus atual e verificar como o agente usa fontes, histórico e abstenção. O [roadmap](docs/ROADMAP.md) registra as etapas planejadas.

## Licença

O código do projeto é distribuído sob a [licença MIT](LICENSE). Dependências e modelos externos mantêm suas próprias licenças.
