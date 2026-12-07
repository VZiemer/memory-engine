# Sobreposição mínima em português

## Mudança

A busca mantém correspondências exatas com a configuração `simple` do PostgreSQL para preservar siglas e nomes técnicos. Cada consulta também recebe a análise `portuguese`, que reduz flexões e descarta palavras funcionais. A busca usa a sobreposição de lexemas distintos. Com um lexema, exige uma coincidência. Com dois ou mais, exige o maior valor entre dois e 40% dos lexemas, arredondado para cima. Correspondências exatas recebem prioridade no componente lexical. Tenant, namespace, histórico e filtro de estado continuam no SQL. A relevância de tags e o feedback seguem compondo a pontuação.

O corpus de 311 eventos e os dois gabaritos anteriores foram mantidos byte a byte. O [conjunto inédito](perguntas-ineditas.json) foi gravado antes da mudança. Inclui cinco positivos, três negativos com vocabulário do corpus e uma pergunta que exige as duas fontes do rollback. O benchmark exige todas as fontes esperadas no top 3, verifica ausência de fontes de outro tenant e exige resultado vazio para negativos.

## Linha de base e variante lexical

| Etapa | Positivos conhecidos completos | Negativos conhecidos vazios | Positivos inéditos completos | Negativos inéditos vazios |
|---|---:|---:|---:|---:|
| Linha de base | 6/14 | 3/3 | 0/5 | 3/3 |
| Sobreposição mínima | 11/14 | 3/3 | 3/5 | 2/3 |

API e MCP coincidiram. A variante preservou os seis acertos conhecidos e recuperou mais cinco. Estado, histórico e isolamento passaram nas duas rodadas. A suíte após a mudança passou com sete testes, incluindo um novo caso HTTP para flexões, sigla técnica, vigência, histórico e abstenção.

A variante lexical não atingiu a meta completa. Q01 trouxe o incidente em lugar da decisão atual. Q02 trouxe a decisão de rollback e perdeu o incidente. Q06 perdeu a idempotência de PIX. Nos inéditos, H01 perdeu a regra de CPF e H02 perdeu a idempotência de PIX. H08 perguntou por cancelamento com uma condição biométrica inexistente e recebeu política de cancelamento e uma regra de cortesia. H03, uma formulação inédita que menciona o loop e AuthKit, recuperou as duas fontes do rollback.

## Como repetir

Suba o banco isolado conforme [README](README.md), aplique Alembic e configure dois tenants de teste distintos. Use `MEMORY_EMBEDDING_PROVIDER=none` para a rodada lexical. Para reconstruir a estatística lexical da linha de base sem trocar o código, use o modo simple-and do diagnóstico SQL no mesmo corpus. Os números de linha de base desta rodada vieram da API original antes da edição, via HTTP e MCP. O [parecer anterior](parecer-busca.md) explica a consulta original e o diagnóstico de zero candidatos.

```powershell
# Ajuste localmente as variáveis MEMORY_TEST_URL, MEMORY_TEST_KEY e MEMORY_TEST_OTHER_KEY.
python -m pytest -q -p no:cacheprovider
python -X utf8 benchmarks/ano_ficticio.py --mcp --strict
```

Cada execução insere a fixture num namespace novo do banco de teste. Use modo estrito para que a presença de um falso positivo ou a falta de qualquer fonte esperada resulte em código 1. As rodadas foram executadas em Windows com Python 3.12, FastAPI, PGlite com pgvector e MCP stdio. Ficam pendentes a execução no PostgreSQL do Compose, a medição de latência e o teste de síntese em um agente Codex. As datas fictícias representam evidências textuais. A API ainda não tem um filtro de vigência por data.

## Experimento híbrido local

Em um processo Ollama separado, baixei e executei BGE-M3, modelo multilíngue. O endpoint local aceitou três entradas de sondagem em português e devolveu vetores de 1024 dimensões. A carga via API gravou 311 memórias sintéticas e a sonda de outro tenant, todas com vetores de 1024 dimensões. Usei um namespace novo no banco descartável, sem reprocessar registros existentes.

Para repetir, inicie Ollama em loopback com um diretório próprio de modelos, rode `ollama pull bge-m3` nesse processo e configure na API de teste:

```powershell
$env:MEMORY_EMBEDDING_PROVIDER='ollama'
$env:OLLAMA_URL='http://127.0.0.1:11445'
$env:OLLAMA_EMBEDDING_MODEL='bge-m3'
$env:MEMORY_EMBEDDING_DIM='1024'
```

Rode o mesmo benchmark após iniciar a API com essas variáveis. O adaptador soma ao ranking a similaridade de cosseno positiva. Nessa configuração experimental qualquer similaridade acima de zero já permite entrada como candidato. O teste observou:

| Etapa | Positivos conhecidos completos | Negativos conhecidos vazios | Positivos inéditos completos | Negativos inéditos vazios |
|---|---:|---:|---:|---:|
| Híbrido BGE-M3, API e MCP | 13/14 | 0/3 | 5/5 | 0/3 |

O híbrido recuperou Q01, Q06, H01 e H02, além de preservar os acertos lexicais. Q02 continuou parcial, com L04 no topo e L03 ausente do top 3. Todos os negativos (Q09, Q10, Q17, H05, H06, H08) retornaram fontes. Estado, histórico e isolamento voltaram a passar. A saída estrita foi 1. A variante híbrida ficou desativada por padrão. Os processos de teste e o Ollama separado foram encerrados.

O próximo experimento deve medir uma guarda semântica calibrada em casos separados, com negativos próximos e diferenças entre a primeira e as demais pontuações. Para casos que exigem incidente e decisão, vale testar expansão pelo vínculo de proveniência dentro do mesmo tenant e namespace. Critério para avançar: preservar os seis acertos iniciais, obter ao menos 11/14 conhecidos, manter todos os negativos conhecidos vazios e exigir as fontes completas no rollback. Medir precisão e abstenção nos inéditos antes de habilitar o híbrido.

## Rodada final de abstenção

Congelei três pares de paráfrase positiva e negativa próxima em [perguntas-finais.json](perguntas-finais.json) antes de executar a variante. Mantive as fixtures e gabaritos anteriores. Comparei 40% e 60% de cobertura mínima de lexemas, mantendo o mínimo de dois para consultas de múltiplos termos e a via exata. A [variante de 60%](experimento_abstencao.py) roda em processo experimental isolado com a mesma API em loopback na porta 58050. Use as mesmas variáveis da API no README e execute `python benchmarks/experimento_abstencao.py`, depois aponte `MEMORY_TEST_URL` para essa porta e rode o benchmark com `--mcp --strict`. Para a linha de base use o entry point Uvicorn padrão. Use um banco isolado com pgvector.

| Grupo | 40% positivos completos | 60% positivos completos | 40% negativos vazios | 60% negativos vazios |
|---|---:|---:|---:|---:|
| Conhecidos | 11/14 | 9/14 | 3/3 | 3/3 |
| Inéditos anteriores | 3/5 | 0/5 | 2/3 | 3/3 |
| Pares finais | 2/3 | 1/3 | 1/3 | 3/3 |

HTTP e MCP coincidiram com 311 eventos por rodada e verificações de estado, histórico e isolamento aprovadas. Ambos os benchmarks retornaram 1 no modo estrito. A suíte padrão passou com 7 testes. O limiar de 60% eliminou os retornos indevidos em H08, F02 e F06, mas perdeu P02 e P05 nas consultas Q03 e Q07, os três positivos antes recuperados nos inéditos e as duas fontes na paráfrase F05. F03 ficou vazio nos dois limiares.

A pergunta Q02 sobre rollback continuou com apenas L04 nas duas rodadas. O corpus congela L04 como sucessora de L02. O incidente L03 é um registro separado, sem vínculo explícito com L04. Expandir uma relação de substituição retornaria a decisão anterior, sem fundamentar a ligação com o incidente. F05 recupera L03 e L04 com a busca padrão ao mencionar a renovação em duas abas. Mantive o limiar padrão de 40% e os embeddings desativados por padrão. A evidência para resolver o rollback de forma auditável pede uma relação causal explícita registrada na ingestão. Encerrei a calibração após esta comparação. PostgreSQL do Compose, latência de produção e síntese dentro do Codex ficaram fora da rodada.
