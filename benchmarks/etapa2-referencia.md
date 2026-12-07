# Etapa 2 — evidência causal por referência exata

## Contrato e decisões

A decisão recuperada pode declarar `causal_reference` na gravação ou substituição pela API ou pelo MCP. O valor é uma referência exata de uma fonte, como o identificador de um ADR, ticket ou PR. A nota de evidência registra esse mesmo valor em `sources` e uma relação `motivated_by` declarada para o incidente. A referência na decisão declara que essa nota contém a evidência causal da própria decisão. Quem grava os dados responde por essa atribuição. O serviço confere a identidade e a citação registradas.

No modo causal da etapa 1, a confirmação direta tem precedência. Quando ela falta, a segunda busca parte da origem já selecionada com sinal lexical e resolve uma única referência registrada. A nota precisa ser única no tenant e namespace, pertencer à mesma entidade da decisão e ser uma decisão distinta. O vínculo exige o ID de alvo já solicitado, fonte exatamente igual à referência e citação literal presente na nota. Para consultas vigentes, origem, nota e destino precisam estar ativos. O campo `provenance=exact_reference`, o ID e estado da nota, as fontes da origem e do alvo e a citação fazem a trilha do caminho comprovado.

A busca limitada a dois registros distingue unicidade de colisão, inclusive se um registro em colisão tiver outro tipo ou estado. Não segue a referência da nota. Um apontamento circular sem evidência direta não resolve a causa. Menções em texto, referências genéricas, prefixos, similaridade, notas de outro escopo e falta de vínculo produzem abstenção. A expansão respeita o orçamento restante e preserva a lista de candidatos e a classificação das pistas. O cliente ainda fornece os IDs da decisão e do incidente no contrato causal. Esta etapa não identifica automaticamente a entidade mencionada em linguagem natural.

## Checkpoint observado

Congelei [o manifesto dos 14 casos](perguntas-referencia.json) antes das mudanças. SHA-256 `FC747FA328E502D1F424AAFF8179F2D1D2295A1933A7D0B874D4C674E7EDB7F8`. Rodei o controle de 311 eventos em um namespace e o suplemento em outro. O suplemento acrescenta uma nota e atribui à cópia de L04 a referência para a nota. Mantém o texto de L04 e os 311 originais intactos. Um terceiro namespace recebeu os nove casos estruturais de isolamento, colisão, ciclo, referência quebrada, genérica, prefixo e nota sem vínculo.

| Medida do conjunto novo | Resultado |
|---|---:|
| Positivos com todas as fontes no top 3 | 1/3 |
| Positivos com todas as fontes no contexto final | 3/3 |
| Confirmações com fonte e citação | 3 |
| Confirmações sem fonte | 0 |
| Apoio causal indevido | 0/11 |
| Abstenção indevida | 0/3 |
| Casos sem suporte causal esperado que preservaram candidatos | 10/11 |
| Pistas entregues no conjunto novo | 0 |

Os 10 casos com candidatos incluem controles com decisão correta e sem prova, além de hipóteses inválidas. O número mede presença de candidatos sob abstenção, não uma taxa homogênea de falsos positivos de ranking. O [resultado por caso](etapa2-referencia-resultados.txt) distingue classificação, top 3 e citação. O orçamento curto também produziu abstenção em um teste adicional. API e MCP coincidiram nos 14 casos.

**Q02 original.** Nos 311 congelados, o top 3 foi só L04 e o contrato se absteve. No suplemento, saiu o mesmo top 3, mas a referência exata em L04 recuperou a nota fora do ranking e a fonte L03. A citação foi “o retorno para AuthKit foi motivado pelo incidente L03, quando duas abas entraram em loop.” A variante sobre reconhecimento facial recuperou L04 e se absteve quanto ao alvo incorreto. Sem histórico, L04 não apareceu como vigente.

**Controles.** O A/B dos 31 casos continuou com 16/22 positivos completos e 3/9 falsos positivos de recuperação, em ambos os modos. Nos sete casos congelados da etapa 1, o top 3 continuou 2/3, o contexto completo 3/3 e o apoio indevido 0/4. A recuperação em negativos próximos continuou 2/3. A suíte manteve oito testes aprovados, incluindo classificação de pistas, orçamento e isolamento. Os [resultados dos contextos da etapa 1](etapa2-controle-etapa1.txt) e os [resultados dos 311](etapa2-controle-311.txt) foram guardados separadamente.

## Reprodução

Use um PGlite com pgvector local e descartável, dois tenants sintéticos e embeddings desativados, como no [README](README.md). Aplique a migration e suba a API antes dos runners.

```powershell
python -m alembic upgrade head
python -m alembic current
python -X utf8 -m pytest -q -p no:cacheprovider
python -X utf8 benchmarks/etapa2_referencia.py
python -X utf8 benchmarks/etapa1_evidencia.py
python -X utf8 benchmarks/revisao_ab.py
```

A migration chegou a `0003 (head)` a partir de `0002`. A rodada ocorreu no Windows via HTTP e MCP stdio. O cliente Codex de linha de comando não estava no PATH e não havia um fluxo de agente Codex local configurado para esse servidor sem alterar configuração global ou consumir serviço externo. Síntese por agente, PostgreSQL nativo, concorrência sob carga e Docker Compose ficam pendentes. O resultado é o checkpoint da etapa 2.
