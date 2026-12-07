# Etapa 3 — candidatos semânticos locais

## Decisão

Mantive o híbrido como experimento **opt-in**. No conjunto novo ele recuperou uma fonte a mais, sem acrescentar falsos positivos observados. O ganho foi de recuperação. As duas respostas sustentadas pelo contrato vieram do estágio lexical e de evidência, e a latência HTTP mediana subiu. Dez perguntas não sustentam mudar o padrão.

## Inventário da implementação

| Camada | O que o código faz |
|---|---|
| Entrada | FastAPI ou MCP stdio. A chave identifica o tenant e o caminho define o namespace. Busca recebe entidade e histórico opcionais, tags, limite e orçamento. Embeddings em gravação exigem `index_embedding=true`. Geração semântica em consulta exige `candidate_mode=hybrid` e um provedor configurado. |
| Normalização e FTS | PostgreSQL aplica `simple` à correspondência literal de `plainto_tsquery`. Preserva siglas e termos exatos. A via relaxada usa `portuguese` para normalizar flexões e palavras funcionais. Não há etapa própria de unaccent, tradução ou reescrita. A guarda exige um lexema se houver só um, ou o maior valor entre dois e 40% dos lexemas distintos. |
| Ranking lexical | Match exato recebe 1 + `ts_rank_cd`. Match relaxado recebe fração de sobreposição. Soma tag em comum e feedback limitado. Mantém o filtro explícito de entidade quando fornecido. Ordena por pontuação, gravação e ID. O SQL limita essa lista a 200 candidatos. |
| Vetores | Ollama local com BGE-M3, 1.024 dimensões e hash do modelo `7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab`. Indexa o texto da memória armazenada. Não divide o texto em trechos nem reindexa textos existentes automaticamente. A requisição Ollama tem timeout configurado no cliente em dez segundos. Valida forma, dimensão e números antes de enviar ao banco. |
| Armazenamento e índices | O PostgreSQL guarda `embedding` como pgvector e `embedding_model` por registro. A consulta semântica faz varredura exata no escopo. Não usa índice vetorial aproximado. Existem índice composto de escopo/entidade/estado e GIN para tags, FTS simples e fontes exatas. A rodada não mediu o uso de índices com EXPLAIN. |
| Fusão e corte | Primeiro monta e reserva o contexto lexical e a evidência. Depois busca até dez candidatos adicionais, com cosseno a partir de 0,65, dimensões válidas, mesmo modelo, tenant, namespace, entidade e estado. Exclui IDs lexicais, pistas já escolhidas e notas ou alvos já entregues na evidência. Preenche vagas restantes com itens `candidate_origin=semantic_only` na ordem de similaridade. O limite de memórias é 1–50, padrão 8, e o orçamento de texto é 256–40.000 caracteres, padrão 6.000. |
| Evidência | A seleção de pistas e a classificação causal/vigente operam sobre o contexto lexical antes da expansão semântica. Causa exige os IDs de origem e destino, uma declaração tipada e uma citação. A referência exata opcional na decisão aponta para uma única nota com vínculo declarado no escopo. Pista permanece sugestão, inclusive quando compartilha tags. Evidência vigente exige uma memória ativa e com fonte. O histórico preserva o estado substituído. |
| Fallback | Provedor desativado ou sem vetor utilizável devolve o mesmo contexto lexical com um status explícito no objeto `hybrid`. Vetores persistidos com outra dimensão são ignorados. `used` indica que a etapa semântica foi executada, podendo adicionar zero itens. Gravação sem flag continua lexical. Indexação explicitamente pedida falha com HTTP 503 se o embedding não estiver disponível. |

O contrato fornece um ponteiro para o suporte do par ou registro informado pelo cliente. Ele não identifica os IDs a partir de uma pergunta aberta e não é uma avaliação de veracidade da resposta de um modelo.

## Medição pareada

Congelei [dez perguntas com gabarito](perguntas-hibrido.json) antes da mudança. SHA-256 `DD802820DC4DF1C5FEE9719656683542E91AA24D3254348A8DD7DD1E4D601EA8`. O executor carregou 311 eventos e, em outro namespace, 311 mais a nota do suplemento comprovado. Esses dois contextos de teste e três registros de sonda somaram 626 embeddings de dimensão 1.024. Os arquivos originais e seus gabaritos permanecem congelados. As duas modalidades consultaram exatamente a mesma carga e opções, variando apenas a geração adicional de candidatos.

| Métrica nas perguntas novas | Lexical | Híbrido |
|---|---:|---:|
| Positivos com todas as fontes no top 3 | 2/6 | 3/6 |
| Positivos com todas as fontes no conjunto exposto até 50 | 2/6 | 3/6 |
| Fontes esperadas encontradas no conjunto exposto até 50 | 3/7 | 4/7 |
| Positivos com todas as fontes no contexto final | 3/6 | 4/6 |
| Negativos que recuperaram candidatos | 2/4 | 2/4 |
| Respostas apoiadas pelo contrato | 2 | 2 |
| Apoio indevido ou sem fonte | 0 | 0 |
| Abstenções indevidas nos dois casos com suporte esperado | 0/2 | 0/2 |
| Mediana HTTP para top 3 | 49,3 ms | 137,9 ms |

O conjunto exposto até 50 usa o limite máximo público e orçamento de 40.000 caracteres. É uma aproximação observável da recuperação de candidatos, sem acesso aos resultados SQL descartados antes ou depois do corte. As latências são de dez chamadas por modo em loopback com modelo já carregado, sem repetições estatísticas. Incluem o serviço e o banco. Houve outros processos de teste na máquina. Não medem latência de produção ou de síntese.

Na paráfrase B05, o híbrido encontrou V05 como candidato semântico. O contrato de vigência se absteve em ambos os modos porque faltava ancoragem lexical. B02, B04, B06 e B08 são os controles negativos de recuperação. A presença de qualquer candidato em pergunta sem evidência difere de apoio indevido. A pergunta causal B07 no suplemento conservou a citação e a expansão por referência. HTTP e MCP tiveram a mesma seleção e classificação. Veja a [saída por caso](etapa3-hibrido-resultados.txt).

Os testes adicionais confirmaram que um candidato puramente semântico recuperado no escopo proprietário não aparece sob outro tenant ou namespace. Um vetor persistido deliberadamente incompatível foi ignorado. API e MCP mantiveram a evidência e os candidatos lexicais com provedor desativado, endereço indisponível e dimensão de resposta incompatível. A gravação lexical continuou funcionando no mesmo cenário. Veja as [sondas de fallback](etapa3-fallback-resultados.txt).

## Controles e reprodução

No [A/B anterior](etapa3-controle-311.txt), os 311 eventos e 31 perguntas preservaram **16/22** positivos completos e **3/9** falsos positivos de recuperação em ambos os modos de revisão. Os resultados da [etapa 1](etapa3-controle-etapa1.txt) foram preservados, com contexto completo 3/3 e apoio indevido 0/4. Na [etapa 2](etapa3-controle-etapa2.txt), contexto completo 3/3 e apoio indevido 0/11. Esses controles rodaram em busca lexical com o provedor de embeddings configurado e sem indexar suas cargas. A migration permaneceu em `0003 (head)` e 12 testes passaram após acrescentar quatro variações inválidas de vetor.

Use um banco de teste vazio com pgvector, dois tenants descartáveis e uma instância local de Ollama com o modelo disponível. Os tokens sintéticos e a URL da API são os mesmos do [README do benchmark](README.md). Configure a API antes de executar:

```powershell
$env:MEMORY_EMBEDDING_PROVIDER='ollama'
$env:OLLAMA_URL='http://127.0.0.1:11446'
$env:OLLAMA_EMBEDDING_MODEL='bge-m3'
$env:MEMORY_EMBEDDING_DIM='1024'
python -m alembic upgrade head
python -m alembic current
python -X utf8 -m pytest -q -p no:cacheprovider
python -X utf8 benchmarks/etapa3_hibrido.py
python -X utf8 benchmarks/etapa3_fallback.py
python -X utf8 benchmarks/revisao_ab.py
python -X utf8 benchmarks/etapa1_evidencia.py
python -X utf8 benchmarks/etapa2_referencia.py
```

Para reproduzir os fallbacks, configure APIs auxiliares na mesma base de teste com provedor desativado, endereço indisponível e dimensão esperada incorreta. Passe seus endereços em `MEMORY_TEST_DISABLED_URL`, `MEMORY_TEST_UNAVAILABLE_URL` e `MEMORY_TEST_DIMENSION_URL`. O runner de fallback também precisa de DATABASE_URL e MEMORY_API_KEYS para isolar a sonda de dimensão persistida. Foi necessário executar parte das sondas em sequência por causa do limite de conexões do PGlite.

Validei Windows, PGlite com pgvector, Ollama isolado em loopback e chamadas MCP stdio. A síntese dentro do Codex em uma sessão limpa segue pendente. O CLI Codex não estava no PATH e não havia uma sessão local pronta com este MCP sem alterar a configuração global ou usar um modelo externo. PostgreSQL nativo, Docker Compose, carga concorrente e índice vetorial aproximado não foram avaliados. Nenhum serviço pago foi usado.
