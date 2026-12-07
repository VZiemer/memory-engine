# Parecer sobre a busca lexical

## Reprodução com 311 eventos

Usei as quatro fixtures existentes, sem editar corpus ou gabaritos. Em PGlite com pgvector, banco exclusivo em 55444 e API em 58044, apliquei `alembic upgrade head`. A API usou o mapeamento `{"review-a":"review-a","review-b":"review-b"}` e embeddings desabilitados. Para recriar, siga o README do benchmark trocando as portas, o diretório do banco e as chaves. No Windows, execute a partir da raiz:

```powershell
$env:MEMORY_TEST_URL='http://127.0.0.1:58044'
$env:MEMORY_TEST_KEY='review-a'
$env:MEMORY_TEST_OTHER_KEY='review-b'
.\.venv\Scripts\python -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python -X utf8 benchmarks/ano_ficticio.py --mcp --strict
$env:DATABASE_URL='postgresql+psycopg://postgres@127.0.0.1:55444/postgres?sslmode=disable'
.\.venv\Scripts\python -X utf8 benchmarks/diagnostico_lexical.py benchmark-ano-2d51574b0bed
```

Troque o namespace pelo valor impresso pelo runner. Suíte 6/6, estado e histórico conferidos em 56 entidades, isolamento preservado. HTTP e MCP deram os mesmos resultados. Cobertura completa no controle 2/9 e na expansão 4/5, com 3/3 negativos vazios. O benchmark estrito retornou 1. Os processos novos de API e banco foram encerrados após a rodada.

## Falhas e controles por caso

O adapter calcula `ts_rank_cd(to_tsvector('simple', content), plainto_tsquery('simple', query))`. Nos casos cegos, sem entidade, tags ou embeddings, a linha só entra como candidata com score lexical positivo. O parser usa AND inclusive para palavras funcionais. A sondagem SQL confirmou **zero candidatos** nos oito positivos perdidos. Nenhum deles chegou à etapa de corte pelo top 3 ou de montagem do contexto.

| Caso | O que a busca original mostrou | Resultado da sondagem |
|---|---|---|
| Q01 | Zero | Português relaxado encontra L05 em 2º. A guarda deixa passar o relato L03 e exclui L05 por cobertura insuficiente. |
| Q02 | Zero | L04 aparece em 1º nas variantes relaxadas. L03 fica sem correspondência lexical com rollback, biblioteca ou sessão e falta ao gabarito completo. |
| Q03 | Zero | P02 aparece em 1º com relaxamento. A exigência literal de código, presente na pergunta, não se alinha a SKU no registro. |
| Q04 | Zero | C02 aparece em 1º com relaxamento. As formas de perguntar quando devo pedir CPF não ocorrem juntas na regra. |
| Q05 | Zero | Português com AND já recupera V05. A redução morfológica aproxima cancelar de cancelamento e confirmada de confirmação. |
| Q06 | Zero | V04 aparece em 1º no OR. A guarda exige quatro termos e descarta V04, cuja redação fala em reenvios e duplicação. |
| Q07 | Zero | P05 aparece em 1º com relaxamento. O registro diz trocou e o parser exige adotada. |
| Q08 | C04 em 1º | A busca literal funciona para duplicação CPF. |
| Q09 | Vazio esperado | OR isolado traz auditoria de login para uma pergunta sobre reconhecimento facial. |
| Q10 | Vazio esperado | Permanece vazio inclusive no OR. É o negativo com menos termos em comum com o corpus. |
| Q11 | V05 em 1º | A sonda do outro tenant ficou ausente nos dois transportes. |
| Q12 | Fonte esperada em 1º, seguida de nota fiscal | Nas variantes por sobreposição a nota fiscal passa a 1º e a mescla cai para 2º. A métrica binária continua verde. |
| Q13 | Zero | A correção de troca de operador aparece em 1º nas variantes relaxadas. |
| Q14 | Incidente esperado em 1º | O caso pede histórico. A presença de um item substituído é intencional. |
| Q15 | Fonte esperada em 1º | A guarda também traz mais dois registros ligados ao vale. |
| Q16 | Fonte esperada em 1º | OR inclui conversão de unidade como segundo resultado. |
| Q17 | Vazio esperado | OR traz registros de pagamento sem evidência sobre íris. |

## Variantes em SQL somente leitura

O [script diagnóstico](diagnostico_lexical.py) usa o mesmo namespace já persistido, isolado por tenant e com o mesmo filtro de situação. As duas variantes AND usam `ts_rank_cd`. As variantes relaxadas contam lexemas portugueses distintos em comum, com desempate por data de gravação e ID. O OR aceita uma coincidência. A guarda aceita uma para consulta de um lexema e, nas demais, exige o máximo entre dois e 40% arredondados para cima. O script conta candidatos e posições antes da montagem. As variantes experimentais rodaram diretamente no SQL e não foram integradas à API ou ao MCP.

| Variante | Todas as fontes no top 3 | Ao menos uma | Negativos vazios | Fontes retornadas que pertencem ao gabarito | Substituídos no top 3 |
|---|---:|---:|---:|---:|---:|
| Simple com AND | 6/14 | 6/14 | 3/3 | 6/7 | 1 |
| Português com AND | 7/14 | 7/14 | 3/3 | 7/8 | 1 |
| Português com OR | 13/14 | 14/14 | 1/3 | 14/47 | 3 |
| Português com guarda | 11/14 | 12/14 | 3/3 | 12/20 | 2 |

Todas as fontes é o critério original para positivos, com comparação exata de IDs. Ao menos uma é uma métrica adicional. Em Q02 ela dá crédito parcial sem recuperar o incidente. A fração de fontes do gabarito entre as retornadas também é adicional e usa os três negativos no denominador de resultados retornados quando há resultados. Ela mede aderência ao gabarito, que não classifica todas as evidências úteis. Os substituídos ocorreram somente nas perguntas cujo histórico foi habilitado. O estado marcado como ativo ainda pode incluir um relato de incidente independente, como L03, e não significa que o incidente está ocorrendo hoje.

As datas simuladas estão no conteúdo. O filtro `history` inclui versões anteriores, mas não implementa vigência em data de referência. Os três negativos são poucos e incluem um caso fácil. O ensaio mede recuperação de fontes, sem avaliar se um agente sintetizaria a resposta correta. PGlite permite inspecionar o parser e repetir consultas, mas esta rodada não verificou plano, latência ou compatibilidade no PostgreSQL 16 do Compose nem um agente dentro do Codex.

## Ordem sugerida e critérios de aceite

1. Congelar os casos atuais para regressão e acrescentar uma amostra independente antes de calibrar pesos. Incluir paráfrases, negativos que compartilham termos com positivos, fontes parciais, regras antigas e casos com duas fontes indispensáveis.
2. Prototipar português com AND como primeiro estágio e relaxamento com guarda quando faltar evidência. Medir a contribuição de raridade de termo e penalizar resultados explicados só por palavras genéricas. O OR irrestrito quebrou dois negativos. Revisar Q01, Q02, Q06 e a posição de Q12 antes de adotar a guarda.
3. Antes de trocar o ranking, exigir na API e no MCP os seis acertos originais preservados, 3/3 negativos vazios, isolamento e estado preservados, e cobertura completa superior a 6/14 também fora dos exemplos usados na calibração. Registrar separadamente posições, casos parciais e fontes indevidas. Repetir no PostgreSQL alvo e testar a síntese em Codex.
4. Tratar consulta por data como evolução independente, com data efetiva estruturada e casos de fronteira para substituições e rollback.
