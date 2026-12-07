# Revisão sob demanda

O Memory Engine oferece dois campos opcionais na mesma resposta de busca. Peça `include_review: true` em `POST /v1/{namespace}/search` ou na ferramenta MCP `context_build`.

- `confirmed_relations` traz um vínculo causal declarado. A resposta identifica a decisão e o incidente, mostra o estado de cada ponta, cita a fonte da decisão e o trecho literal usado para fundamentar o vínculo. `confirmation: declared` identifica a origem da confirmação.
- `hints` traz uma pista marcada como `unconfirmed`. O motivo é verificável na resposta. O incidente compartilha entidade e tags com uma memória recuperada. A pista informa o ID da âncora e as tags compartilhadas.

## Como registrar e consultar

1. Grave no mesmo tenant e namespace a decisão X e o incidente Y. Registre em X uma frase explícita que atribua o rollback a Y, junto da referência da decisão.
2. Chame `POST /v1/{namespace}/review/{entity}` com `origin_id`, `target_id`, `relation_type: motivated_by`, `evidence_source` e `evidence_quote`. No MCP use `memory_confirm_relation`; a ferramenta já declara o tipo `motivated_by`.
3. Busque a decisão com `include_review: true`. O cliente deve apresentar as relações confirmadas e as pistas com seus rótulos de origem e estado.

A operação de revisão valida a entidade da decisão, resolve as duas pontas pelo escopo autenticado e exige que a fonte declarada conste na lista de fontes da decisão e que a citação esteja literalmente no texto. Quem envia a declaração é responsável por confirmar que a citação sustenta a causalidade. O serviço verifica a presença do texto e da referência. Nenhum modelo interpreta o texto nem infere que a causalidade é verdadeira. Uma segunda chamada idêntica devolve `changed: false` com a confirmação original. Para o mesmo vínculo, evidência diferente é rejeitada. O índice exclusivo e as duas chaves estrangeiras compostas sustentam a identidade e o escopo no banco.

A expansão é de um salto a partir de até três memórias selecionadas com sinal lexical positivo. Um resultado escolhido só pelo filtro de entidade não serve de âncora. O banco limita a resposta a três relações e uma pista, e a aplicação usa até 2.400 caracteres do orçamento restante da busca. Os registros auxiliares ficam fora da lista ranqueada e dos IDs de feedback da recuperação. Na busca vigente, ambas as pontas da relação e da pista precisam estar ativas. Com histórico, um registro substituído pode aparecer com seu estado explícito. A operação é síncrona e independente da consolidação de snapshots existente.

## Demonstração auditável

A fixture de integração em [tests/test_review.py](../tests/test_review.py) registra três fatos sintéticos sobre login:

- X é a decisão “Rollback Âmbar motivado pelo loop de renovação em duas abas.” A fonte registrada é ADR-FICT-01.
- Y é o incidente “Loop de renovação em duas abas.” O operador confirma X motivada por Y com a citação literal da decisão.
- Z registra que um campo perde foco durante a autenticação. Ele compartilha entidade, tag e até uma referência com X. A busca por Âmbar mostra Y nas relações confirmadas e Z somente nas pistas.

A mesma fixture testa fonte e citação inválidas, IDs inexistentes, tenant e namespace cruzados, entidade incorreta, retry, conflito de evidência, orçamento reduzido, consultas sem âncora e o comportamento de histórico após substituir incidentes. A confirmação e a recuperação com as duas listas também são exercitadas via MCP stdio.

## Teste observado

Em Windows, subi um PGlite com pgvector em loopback e um banco descartável. Usei a configuração do [benchmark](../benchmarks/README.md) com dois tenants de teste e embeddings desativados.

```powershell
python -m alembic upgrade 0001
python -m alembic upgrade head
python -m alembic current
python -m uvicorn memory_engine.interfaces.api:app --host 127.0.0.1 --port 58051
```

Em outro terminal com as duas chaves de teste e `MEMORY_TEST_URL` apontando para essa API:

```powershell
python -X utf8 -m pytest -q -p no:cacheprovider
python -X utf8 benchmarks/ano_ficticio.py --mcp --strict
```

A migration chegou a `0002 (head)` e oito testes passaram. API e MCP reproduziram a mesma pontuação anterior nos 311 eventos, sem alterar fixtures ou critérios.

| Grupo | Positivos completos antes e depois | Negativos vazios antes e depois |
|---|---:|---:|
| Conhecidos | 11/14 | 3/3 |
| Inéditos anteriores | 3/5 | 2/3 |
| Pares finais | 2/3 | 1/3 |

O modo estrito continua retornando 1. Em particular, o rollback incompleto no benchmark antigo permanece incompleto em `memories`. A demonstração da relação declarada é uma prova separada. O teste de estado, histórico e isolamento do corpus passou. PostgreSQL nativo, concorrência sob carga, Docker Compose e síntese no agente Codex ficaram fora desta rodada.

Os modos opcionais `evidence_mode=causal` com os IDs de origem e destino e `evidence_mode=current` com o ID do registro acrescentam o campo `evidence`. Veja o [contrato e o checkpoint de evidência](../benchmarks/etapa1-evidencia.md).

Uma decisão pode indicar `causal_reference` para uma nota com vínculo declarado. Em modo causal, a busca exata resolve essa referência somente quando a decisão já estiver entre os candidatos. Veja o [contrato e os resultados da etapa 2](../benchmarks/etapa2-referencia.md).
