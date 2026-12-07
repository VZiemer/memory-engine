# Parecer de adoção do BM25

**Decisão: manter FTS como padrão.** BM25 fica disponível com `lexical_ranker: "bm25"` em `POST /v1/{namespace}/search` e em `context_build` pelo MCP stdio. O modo explícito não requer serviço ou dependência extra.

## O que foi implementado

Okapi BM25 usa `k1 = 1,2` e `b = 0,75`, fixados antes da medição:

```text
IDF(t) = ln(1 + (N - df(t) + 0,5) / (df(t) + 0,5))
BM25(d,q) = Σ IDF(t) × tf(t,d) × (k1 + 1)
                     / (tf(t,d) + k1 × (1 - b + b × dl(d)/avgdl))
```

O PostgreSQL normaliza o texto e a consulta com `to_tsvector('simple', ...)`. Conta a frequência a partir das posições de cada lexema. O comprimento é a soma das ocorrências emitidas pelo parser, sujeito aos limites de posições do `tsvector`. A consulta usa lexemas distintos. N, df e avgdl vêm de **todos os registros após filtrar tenant, namespace, entidade quando informada e estado conforme `history`**, antes da seleção de candidatos. Tags influenciam a seleção FTS original e não filtram o corpus estatístico de BM25.

A consulta de BM25 pontua somente os IDs retornados pelo FTS original, até 200. Usa a ordenação original para desempates. Se houver no máximo um item, nenhuma pontuação útil ou mais de 5.000 documentos no escopo filtrado, a pontuação BM25 é omitida. No modo opt-in, o campo `ranking` informa o ranker aplicado e se houve prioridade de fonte exata.

A variante final usa a igualdade literal e sensível a maiúsculas entre a consulta, aparada nas bordas, e as entradas de `sources`. Já no pool, a fonte exata fica à frente da ordenação por BM25. Isso não cria uma busca por ID fora do pool. O BM25 puro foi medido antes desse ajuste e tem [saída própria](bm25-sem-prioridade-id.txt). Nenhuma variante ampliou a recuperação FTS. A etapa híbrida, quando solicitada à parte, continua preenchendo vagas após a busca lexical.

Histórico, isolamento e orçamento são aplicados pelos caminhos existentes. A pontuação BM25 não cria evidência nem relaxa as regras para causa ou vigência. Uma mudança de ordem pode mudar quais âncoras chegam ao contexto. Por isso a avaliação compara ranking e cobertura final, contando somente fontes com suporte verificado. Pistas não contam como evidência. A consulta causal continua recebendo os IDs das pontas do cliente.

## Protocolo

Congelei [14 perguntas novas](perguntas-bm25.json) antes da implementação. SHA-256 `2E89A3E2902B6E3BF9166270B937A80773E84B3A0AE308EFC9D4A0D756298122`. Incluem perguntas naturais, paráfrase, termos técnicos, ID exato, ID quase igual e negativos lexicalmente próximos. Confirmei os hashes das duas fixtures de eventos e dos gabaritos anteriores.

O runner compara os dois rankers em cada namespace, com a mesma consulta, escopo, histórico, orçamento e candidatos FTS. Carrega 311 eventos e usa os suplementos das etapas 1 e 2 em namespaces separados. As 67 perguntas compreendem os 31 controles originais, 14 novas, 7 da etapa 1, 5 consultas da etapa 2 no corpus e suplementos e 10 da etapa 3 na sua configuração lexical. Para cada pergunta, faz três chamadas HTTP por modo com ordem alternada e confere, via MCP, candidatos entregues, evidência e pistas. Os [resultados por consulta](bm25-resultados.txt) incluem top 3, contexto, contagem do pool e mediana HTTP. A medição geral é a mediana das 201 chamadas de cada modo, em loopback. Ela não mede throughput, carga concorrente nem plano de execução em PostgreSQL nativo.

## Resultados e decisão de adoção

| Grupo | Top 3 completo FTS → BM25 | Contexto completo FTS → BM25 | Negativos com candidatos FTS → BM25 |
|---|---:|---:|---:|
| Controle original, 311 eventos e 31 perguntas | 16/22 → 16/22 | 16/22 → 16/22 | 3/9 → 3/9 |
| 14 perguntas novas | 8/9 → 8/9 | 8/9 → 8/9 | 3/5 → 3/5 |
| Etapa 1, controles com fonte esperada no ranking | 3/4 → 3/4 | 4/4 → 4/4 | 2/3 → 2/3 |
| Etapa 2, cinco casos do corpus e suplemento | 1/2 → 0/2 | 2/2 → 2/2 | 2/3 → 2/3 |
| Etapa 3, recuperação lexical | 2/6 → 2/6 | 3/6 → 3/6 | 2/4 → 2/4 |

Nos grupos com pedido explícito de evidência, os dois modos entregaram os sete apoios esperados e se abstiveram nos 15 casos restantes. Houve zero apoios indevidos e zero abstenções indevidas nesse conjunto. A etapa 1 tem quatro casos com fonte esperada no ranking porque E03 espera ver a decisão candidata mesmo sem suporte causal. O denominador de evidência da etapa 1 continua sendo três positivos e quatro abstenções.

O BM25 puro perdeu M07, a consulta pela fonte `EXP-clientes-mescla-05`, e ficou em 7/9 entre os positivos novos. Com a prioridade literal, essa fonte passou do segundo lugar do FTS ao primeiro, restaurando 8/9. M03, uma paráfrase de cancelamento, continuou com pool vazio nos dois modos. Para M13, o ID quase igual ainda recuperou candidatos de texto nos dois modos. A prioridade não promoveu nenhum como ID exato. Em R03, a nota causal caiu do top 3 na variante BM25, mas a expansão por referência exata manteve o contexto com as três fontes.

A mediana HTTP geral foi **40,24 ms para FTS** e **43,64 ms para BM25 com prioridade literal**. O BM25 com pontuação foi aplicado em 21 das 67 consultas. A mediana geral inclui as consultas que usaram o fallback de ordenação FTS. A variante não deu ganho de completude no conjunto congelado ou nas perguntas novas e perdeu uma completude no top 3 do suplemento de referência. Por isso não substituí o padrão.

Também rodei os [14 casos de referência da etapa 2](bm25-controle-etapa2.txt), incluindo colisão e isolamento, com BM25 puro. O contexto ficou completo em 3/3 positivos e houve 0/11 apoios indevidos. No [controle com BGE-M3 real](bm25-controle-etapa3.txt), configurei BM25 puro no estágio lexical e comparei lexical e híbrido. O top 3 foi de 2/6 a 3/6 e o contexto completo de 3/6 a 4/6. Os negativos com candidatos ficaram em 2/4 e os dois apoios esperados foram preservados, sem apoio indevido. As consultas desse último controle não tinham um ID literal de fonte para priorizar. Esses números são da geração semântica adicional em separado, fora da comparação do mesmo pool FTS.

## Reprodução

Use um banco vazio de teste com dois tenants, como no [README](README.md). A API e o processo que roda a suíte precisam das variáveis de banco e mapeamento de chaves quando o teste consulta as estatísticas do banco diretamente. Configure as variáveis MEMORY_TEST_URL, MEMORY_TEST_KEY e MEMORY_TEST_OTHER_KEY para a API descartável.

```powershell
python -m alembic upgrade head
python -m alembic current
python -X utf8 -m pytest -q -p no:cacheprovider
python -X utf8 benchmarks/benchmark_bm25.py
$env:MEMORY_TEST_LEXICAL_RANKER='bm25'
python -X utf8 benchmarks/etapa2_referencia.py
# Para o controle híbrido, aponte MEMORY_TEST_URL para a API isolada com Ollama local.
python -X utf8 benchmarks/etapa3_hibrido.py
```

A suíte final passou com 13 testes. O novo teste verifica a fórmula contra uma conta independente, a população filtrada de N e df, histórico, prioridade de fonte e fallback sem termos. A migration chegou a `0003 (head)`, sem mudança de esquema nesta etapa. Validei API e MCP stdio no Windows com PGlite e pgvector e, para o controle híbrido, BGE-M3 local já existente. PostgreSQL nativo, Docker Compose, plano de execução e síntese pelo agente Codex continuam fora dessa medição.
