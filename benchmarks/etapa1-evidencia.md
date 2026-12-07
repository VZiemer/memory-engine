# Etapa 1 — contrato de evidência

## Decisão de contrato

A lista `memories` continua sendo o ranking de candidatos. `hints` continua sendo sugestão contextual com motivo, separada de `confirmed_relations`. A nova seção opcional `evidence` descreve suporte verificável para um escopo solicitado. Ela retorna `supported` com um ponteiro `field` e `index` para um item já entregue, ou `abstained` com um motivo. O ponteiro não duplica conteúdo. O orçamento anterior de memórias e revisão continua limitando os textos.

- `evidence_mode=causal` recebe `evidence_origin_id` e `evidence_target_id`. O suporte vem exclusivamente da relação tipada, declarada e citada entre as pontas informadas. A origem precisa ter sido selecionada pelo ranking com sinal lexical positivo. Estado e escopo são verificados pelo caminho de revisão existente. Candidatos, pistas e coocorrência não servem de confirmação.
- `evidence_mode=current` recebe `evidence_origin_id`. O ponteiro exige um candidato recuperado com sinal lexical positivo, fonte registrada e estado ativo. O histórico pode continuar exibindo registros obsoletos como candidatos, mas eles não dão suporte à resposta vigente.
- Sem os IDs necessários, o motivo é `explicit_scope_required`. Com IDs e sem suporte entregue, inclusive se a citação não couber no orçamento, o motivo é `no_support_in_context`. A decisão recuperada continua em `memories`.

O cliente informa a intenção e os IDs. A API e a ferramenta MCP `context_build` recebem os mesmos campos. O serviço não interpreta a pergunta como uma proposição, não resolve referências implícitas e não valida se uma citação prova semanticamente a declaração humana. O status fala do par ou registro especificado. Clientes que omitem o modo mantêm o contrato anterior. O modo causal já aciona a revisão. A revisão exploratória anterior continua disponível com `include_review=true`.

## Protocolo e checkpoint

Congelei [sete perguntas e os resultados esperados](perguntas-evidencia.json) antes da implementação. SHA-256 do arquivo: `2CDBA89A664A6DDEF340105BFD9024FC0744979DB5EE00E6BB9CA02C9DE79203`. Os casos incluem hipótese causal próxima com outro incidente, uma hipótese sem ID de alvo, decisão sem causa registrada e decisão substituída. Rodei o corpus congelado e o suplemento em namespaces separados. A única declaração causal na rodada nova usa a nota suplementar e sua citação original.

Comparei o mesmo ranking com e sem os parâmetros novos. HTTP e MCP entregaram os mesmos candidatos, evidência e pistas. A suíte passou com oito testes e exercitou pista com tag compartilhada, falta de vínculo mesmo com par explícito, tentativa com alvo fora do tenant/namespace, orçamento insuficiente e estado vigente após substituição.

| Medida nos sete casos novos | Resultado |
|---|---:|
| Candidatos SQL, soma por pergunta antes e depois | 9 → 9 |
| Positivos com todas as fontes no top 3 | 2/3 |
| Positivos com todas as fontes no contexto com evidência | 3/3 |
| Negativos próximos sem fontes esperadas que recuperaram candidatos | 2/3 |
| Apoio indevido do contrato | 0/4 |
| Confirmações causais sem fonte | 0 |
| Abstenções indevidas nos positivos | 0/3 |
| Pistas no conjunto congelado e suplemento | 0 |
| Ocorrências de obsoletos no ranking histórico | 4 |

E02 recuperou um incidente relacionado ao foco e se absteve de confirmar causalidade. E03 preservou a decisão L04 e indicou falta de escopo explícito para confirmar causa. E05 preservou L04 para consulta histórica, com abstenção para vigência. E06 trouxe a nota no ranking e só completou as fontes por meio da relação. A fixture da suíte testa pistas com tags, ausentes do carregamento usado pelos benchmarks. Veja a [saída por caso](etapa1-evidencia-resultados.txt).

No [controle dos 311 e 31 casos](etapa1-controle-resultados.txt), o A/B antigo continuou com **16/22** positivos completos e **3/9** falsos positivos em ambos os modos. Nenhum acerto conhecido foi perdido. Esses falsos positivos são da recuperação. A rodada mede o contrato de evidência, não a síntese de um agente.

## Reprodução

Windows com PGlite e pgvector em loopback, migration `0002 (head)`, dois tenants sintéticos e embeddings desativados. Prepare a API e o ambiente de teste conforme o [README](README.md).

```powershell
python -m alembic upgrade head
python -X utf8 -m pytest -q -p no:cacheprovider
python -X utf8 benchmarks/etapa1_evidencia.py
python -X utf8 benchmarks/revisao_ab.py
```

A execução por agente Codex em sessão limpa ficou pendente. O executável Codex não estava no PATH e o endpoint Ollama padrão estava indisponível. A execução disponível validou API e cliente MCP stdio, sem alterar configuração global ou usar um modelo externo. PostgreSQL nativo e Docker Compose ficam fora desta etapa. Este documento é o checkpoint para a etapa 2.
