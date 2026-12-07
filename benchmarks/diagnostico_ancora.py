"""Diagnostic Q02 run with natural retrieval and a known, test-only anchor."""
import asyncio
import json
import os
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx

from ano_ficticio import all_events, fixture, load_and_check, request, search_args, search_mcp
from memory_engine.application.ranking import assemble
from memory_engine.domain.models import Scope, SearchInput
from memory_engine.interfaces.bootstrap import build_service
from revisao_ab import source_list


def diagnose(mode, url, key, other, tenant, events, case, anchor, quote=None):
    namespace = "q02-anchor-" + uuid4().hex[:12]
    base = f"{url}/v1/{namespace}"
    with (
        httpx.Client(base_url=base, headers={"Authorization": f"Bearer {key}"}, timeout=30) as primary,
        httpx.Client(base_url=base, headers={"Authorization": f"Bearer {other}"}, timeout=30) as secondary,
    ):
        ids = load_and_check(primary, secondary, events)
        if quote is not None:
            added = request(primary, "POST", "/review/login", json={
                "origin_id": ids[anchor], "target_id": ids["L03"],
                "evidence_source": anchor, "evidence_quote": quote,
            })
            assert added["changed"] is True
        args = dict(search_args(case), include_review=True)
        natural = request(primary, "POST", "/search", json=args)
        history = request(primary, "GET", "/history/login")
    mcp, = asyncio.run(search_mcp(url, key, namespace, [case], include_review=True))
    assert natural["memories"] == mcp["memories"]
    assert natural["confirmed_relations"] == mcp["confirmed_relations"]
    assert natural["hints"] == mcp["hints"]
    by_source = {row["sources"][0]: row for row in history}
    service = build_service()
    scope = Scope(tenant=tenant, namespace=namespace)
    query = SearchInput(**args)
    known = dict(by_source[anchor], id=UUID(ids[anchor]))
    known["lexical"] = 1.0  # test-only injection at the selected-anchor boundary
    items, chars = assemble([known], query.limit, query.char_budget)
    expanded = service._search_review(scope, query, items, chars)

    def summarize(pack):
        return {
            "fontes_iniciais": source_list(pack["memories"]),
            "fontes_finais": sorted(set(source_list(pack["memories"]) + [
                source for link in pack["confirmed_relations"] for source in link["target_sources"]
            ])),
            "vinculos": [
                {"origem": link["evidence_source"], "destino": link["target_sources"],
                 "citacao": link["evidence_quote"], "origem_estado": link["origin_status"],
                 "destino_estado": link["target_status"]}
                for link in pack["confirmed_relations"]
            ],
        }

    result = {
        "cenario": mode, "pergunta": case["query"], "historico": query.history,
        "gabarito_original": case["sources"], "top3_natural_api_mcp": summarize(natural),
        "ancora_diagnostica": anchor, "gabarito_da_ancora": sorted({anchor, "L03"}),
        "expansao_diagnostica": summarize(dict(memories=items, **expanded)),
        "citacoes": {source: by_source[source]["content"] for source in {anchor, "L03", "L04"}},
    }
    if quote is None:
        assert expanded["confirmed_relations"] == []
        assert result["expansao_diagnostica"]["fontes_finais"] == [anchor]
    else:
        assert result["expansao_diagnostica"]["fontes_finais"] == result["gabarito_da_ancora"]
        link, = expanded["confirmed_relations"]
        assert (link["evidence_source"], link["target_sources"], link["evidence_quote"]) == (anchor, ["L03"], quote)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return result


def main():
    url = os.environ["MEMORY_TEST_URL"].rstrip("/")
    key = os.environ["MEMORY_TEST_KEY"]
    other = os.environ["MEMORY_TEST_OTHER_KEY"]
    db_url = os.environ["DATABASE_URL"]
    mapping = json.loads(os.environ["MEMORY_API_KEYS"])
    if any(urlsplit(value).hostname not in {"localhost", "127.0.0.1", "::1"} for value in (url, db_url)):
        raise SystemExit("Use a dedicated local API and database.")
    tenant = mapping[key]
    assert tenant != mapping[other]
    assert os.environ.get("MEMORY_EMBEDDING_PROVIDER", "none") == "none"
    case = next(case for case in fixture("perguntas.json") if case["id"] == "Q02")
    events = all_events()
    assert len(events) == 311
    common = (url, key, other, tenant)
    frozen = diagnose("311 congelados", *common, events, case, "L04")
    supplement = fixture("revisao-ab-suplemento.json")
    notes = [*events, supplement["event"]]
    diagnose("312 com nota separada", *common, notes, case, supplement["event"]["id"], supplement["quote"])
    quote = "Esta decisão foi motivada pelo incidente L03."
    amended = [
        dict(event, content=event["content"] + " " + quote) if event["id"] == "L04" else event
        for event in notes
    ]
    variant = diagnose("312 com evidência anexada à cópia de L04", *common, amended, case, "L04", quote)
    print(json.dumps({
        "top3_Q02_preservado": frozen["top3_natural_api_mcp"]["fontes_iniciais"]
        == variant["top3_natural_api_mcp"]["fontes_iniciais"]
    }))


if __name__ == "__main__":
    main()
