# A/B da revisão sob demanda nos 311 eventos

## Protocolo

Apliquei Alembic até `0002 (head)` em banco PGlite com pgvector isolado. A suíte passou com oito testes. O [runner pareado](revisao_ab.py) carrega uma única vez os 311 eventos em um namespace por rodada. Mantém tenant, namespace, consulta, histórico, limite de três, orçamento e ranking iguais. Envia `include_review=false` em A e `true` em B, tanto via HTTP como via MCP stdio. Embeddings desativados. As duas fixtures e os quatro arquivos de perguntas preservaram seus hashes.

A métrica de ranking exige todos os IDs esperados em `memories`. A métrica de contexto acrescenta somente os IDs de destino das relações declaradas e verificadas no manifesto da rodada. Pistas ficam fora das duas métricas. Uma pergunta negativa com qualquer fonte na métrica aplicável conta como falso positivo. Relação indevida é a que foge do par autorizado, do tipo, da fonte, da citação ou do estado de confirmação esperados. O runner verifica igualdade HTTP/MCP, igualdade de ranking A/B, escopo dos IDs devolvidos e que resultados vigentes estão ativos. As sondas de leitura em outro tenant e namespace retornaram listas vazias. O carregamento também confere histórico das 56 entidades e rejeição de substituição cruzada.

## Inventário e decisão de ingestão

| Classe | Registros |
|---|---:|
| Fato | 100 |
| Decisão | 53 |
| Incidente | 52 |
| Lição | 51 |
| Restrição | 7 |
| Procedimento | 48 |
| Total | 311 |

Há 58 substituições e 247 referências genéricas em 240 registros. Os 48 vínculos genéricos que saem de decisões apontam para fatos iniciais. Há também 48 referências incidente→decisão, 48 fato→incidente, 48 lição→fato, 48 procedimento→lição e 7 lição→lição. A direção incidente→decisão, por exemplo, indica o contexto anterior ao problema. Invertê-la inventaria uma afirmação de causalidade. O carregador não atribui tags a este corpus, condição necessária para as pistas atuais de entidade e tags em comum.

O candidato mais próximo foi L04→L03. L04 registra “Rollback para AuthKit após loop de renovação de sessão em duas abas.” L03 registra “Login em duas abas entra em loop durante a renovação simultânea com SessionBee.” Os textos descrevem o mesmo cenário com bastante especificidade. O “após” documenta a sequência. A fonte de L04 não cita L03 nem declara que esse registro foi a causa. A aresta explícita de L04 é a substituição de L02. Usei como critério conservador uma atribuição causal que identifique o incidente. Portanto **nenhuma relação foi registrada nos 311 congelados**. P04, C04 e V04 são lições com substituição registrada de incidentes, um tipo diferente de decisão motivada por incidente. A cadeia do foco preso também tem decisão anterior, incidente e lição posterior, sem uma declaração causal elegível para o contrato atual.

## Resultado observado nos 311

| Grupo | Top 3 A → B | Contexto completo A → B | Falsos positivos A → B |
|---|---:|---:|---:|
| Controle | 6/9 → 6/9 | 6/9 → 6/9 | 0/2 → 0/2 |
| Expansão | 5/5 → 5/5 | 5/5 → 5/5 | 0/1 → 0/1 |
| Inéditos | 3/5 → 3/5 | 3/5 → 3/5 | 1/3 → 1/3 |
| Pares finais | 2/3 → 2/3 | 2/3 → 2/3 | 2/3 → 2/3 |
| Total | 16/22 → 16/22 | 16/22 → 16/22 | 3/9 → 3/9 |

HTTP e MCP coincidiram nos 31 casos em ambas as condições. A e B devolveram zero relações, zero relações indevidas e zero pistas. Isso confirma a ausência de expansão sem declaração ou tags, com a limitação de que não mede precisão de vínculos positivos nesse corpus.

Q02 recuperou L04 sozinho em A e B. F05 e H03, que mencionam o incidente ou o cenário com maior especificidade, recuperaram L03 e L04 no ranking. Q14 recuperou a fonte histórica esperada do incidente de foco. F06, o negativo histórico sobre SAML, retornou L04. O negativo H08 trouxe V05 e a regra de cortesia, e F02 trouxe V05. Esses três falsos positivos já estavam no ranking. Nenhuma relação ou pista os introduziu. O [inventário caso a caso](revisao-ab-311.txt) lista gabarito, ranking e contexto por condição.

## Rodada suplementar isolada com 312 eventos

Antes de executar, defini [um registro e três sondas adicionais](revisao-ab-suplemento.json). Em outro namespace, carreguei os mesmos 311 mais a nota retrospectiva sintética `SUP-ADR-01`. A declaração de origem `SUP-ADR-01` → destino `L03` usa a própria fonte `SUP-ADR-01` e o trecho “o rollback para AuthKit foi motivado pelo incidente L03, loop de renovação simultânea em duas abas.” A inserção foi idempotente e tentativas de confirmar a mesma relação com as pontas de outro tenant ou namespace foram rejeitadas.

| Caso | Top 3 A → B | Contexto A → B |
|---|---|---|
| Q02 original repetido | L04 → L04 | Incompleto → incompleto |
| S01, âncora na nota | SUP-ADR-01 → SUP-ADR-01 | Incompleto → completo com L03 |
| S02, negativo próximo sobre biometria | Vazio → vazio | Vazio → vazio |
| S03, negativo sem âncora | Vazio → vazio | Vazio → vazio |

A única relação retornada foi a autorizada em S01, sem relações indevidas ou pistas. O ganho de 0/1 para 1/1 no contexto do grupo suplementar demonstra o mecanismo com evidência adicional. Q02 não recuperou a nota adicional no top 3 e a expansão de um salto, portanto, não a percorreu. O [inventário da rodada suplementar](revisao-ab-312.txt) mantém esse resultado fora das métricas originais.

## Reprodução e próximo passo

Siga a preparação do banco local no [README](README.md). Suba a API com dois tenants descartáveis, embeddings desativados e o endereço de teste em loopback. No Windows, use o Python do ambiente do projeto:

```powershell
python -m alembic upgrade head
python -m alembic current
python -X utf8 -m pytest -q -p no:cacheprovider
python -X utf8 benchmarks/revisao_ab.py
python -X utf8 benchmarks/revisao_ab.py --suplemento
```

O A/B imprime a classificação por caso e usa assertivas para divergência dos transportes, alterações no ranking e escopo. Ele registra falhas de relevância como resultado medido. Foram executados SQL via PGlite, API e MCP stdio, sem Docker. PostgreSQL nativo, concorrência, latência e síntese dentro do Codex não foram avaliados aqui.

O próximo passo é registrar causalidade e tags na ingestão de um conjunto anotado e reproduzível, mantendo os 311 congelados como controle. Depois, medir quantas perguntas recuperam primeiro uma âncora útil e quantas recuperam todas as fontes com a expansão. Em paralelo, os falsos positivos de ranking exigem avaliação de abstenção própria.

## Diagnóstico da pergunta original com âncora conhecida

Reexecutei a pergunta Q02, “Por que houve rollback da biblioteca de sessão?”, com histórico habilitado e limite de três. Usei três namespaces separados. Em cada um, carreguei os eventos pela API e conferi que HTTP e MCP devolveram os mesmos resultados no caminho natural. Depois forneci uma memória persistida como âncora conhecida diretamente à mesma função de expansão e ao mesmo cálculo de orçamento. O sinal lexical usado para a injeção existe apenas no runner de teste. A aplicação e as fixtures congeladas não foram alteradas.

| Cenário | Top 3 natural | Contexto natural com revisão | Âncora de teste | Fontes esperadas para a âncora | Contexto com âncora de teste |
|---|---|---|---|---|---|
| 311 congelados, controle negativo | L04 | L04 | L04 | L04 + L03 | L04, sem vínculo |
| 312, nota separada | L04 | L04 | SUP-ADR-01 | SUP-ADR-01 + L03 | SUP-ADR-01 + L03 |
| 312, variante com evidência na cópia de L04 | L04 | L04 + L03 | L04 | L04 + L03 | L04 + L03 |

L03 registra “Login em duas abas entra em loop durante a renovação simultânea com SessionBee.” No suplemento, SUP-ADR-01 declara “o rollback para AuthKit foi motivado pelo incidente L03, loop de renovação simultânea em duas abas.” No cenário de cópia, anexei a L04 a frase “Esta decisão foi motivada pelo incidente L03.” O banco manteve L04 como substituída e L03 como ativa. O resultado do último cenário é histórico e não promove L04 para vigente.

Q02 tem gabarito original L04 + L03. A execução com SUP-ADR-01 fornecida manualmente tem outro par esperado e não entra nessa métrica original. A consulta diagnóstica também é distinta de S01, em que a pergunta “Marfim” recuperou a nota naturalmente. Na terceira variante, a evidência explícita foi inserida apenas na cópia isolada e alterou o contexto de Q02 sem alterar seu ranking natural. O A/B congelado permanece em 16/22 e 3/9 em ambos. Não medi o efeito da cópia enriquecida nas outras 30 perguntas.

Para reproduzir, use a configuração de API, banco e duas chaves do A/B, passando ao processo do runner as mesmas variáveis DATABASE_URL e MEMORY_API_KEYS usadas pela API. Embeddings desativados.

```powershell
python -X utf8 benchmarks/diagnostico_ancora.py
```

A [saída por cenário](diagnostico-ancora-resultados.txt) inclui as citações, os estados e as fontes finais. A rodada usou PGlite com pgvector e MCP stdio. Seguem pendentes a validação em PostgreSQL nativo e a síntese no agente Codex.
