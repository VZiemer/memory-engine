"""Paired review benchmark on the frozen corpus; optional isolated supplement."""
import argparse
import asyncio
from collections import Counter
import json
import os
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from ano_ficticio import all_events, fixture, load_and_check, request, search_args, search_mcp


GROUPS = {
    "controle": "perguntas.json",
    "expansao": "perguntas-expansao.json",
    "ineditos": "perguntas-ineditas.json",
    "pares_finais": "perguntas-finais.json",
}


def source_list(rows):
    return [source for row in rows for source in row["sources"]]


def signature(pack, case, ids, allowed):
    rows = pack["memories"]
    links = pack.get("confirmed_relations", [])
    hints = pack.get("hints", [])
    ranked = source_list(rows)
    reverse = {identifier: source for source, identifier in ids.items()}
    signatures = []
    invalid = 0
    for link in links:
        pair = (reverse[link["origin_id"]], reverse[link["target_id"]])
        assert pair[0] in ranked
        authorized = allowed.get(pair)
        valid = (
            authorized == link["evidence_quote"]
            and link["evidence_source"] == pair[0]
            and link["relation_type"] == "motivated_by"
            and link["confirmation"] == "declared"
            and link["target_sources"] == [pair[1]]
        )
        invalid += not valid
        if not case["history"]:
            assert link["origin_status"] == link["target_status"] == "active"
        signatures.append((pair, link["target_status"], link["evidence_quote"], valid))
    assert set(ranked + source_list(hints)) <= set(ids)
    assert case["history"] or all(row["status"] == "active" for row in [*rows, *hints])
    assert all(hint["status_of_suggestion"] == "unconfirmed" for hint in hints)
    assert not (set(source_list(hints)) & {pair[1] for pair, _, _, _ in signatures})
    return (ranked, signatures, source_list(hints), invalid)


def classify(expected, found):
    return ("completo" if expected <= found else "incompleto") if expected else (
        "falso_positivo" if found else "vazio")


def compare(cases, http_runs, mcp_runs, ids, allowed):
    totals = {}
    for index, (group, case) in enumerate(cases):
        expected = set(case["sources"])
        stats = totals.setdefault(group, Counter())
        stats["positivos" if expected else "negativos"] += 1
        result = {"grupo": group, "id": case["id"], "historico": case["history"],
                  "esperadas": sorted(expected)}
        for enabled in (False, True):
            http_pack = http_runs[enabled][index]
            mcp_pack = mcp_runs[enabled][index]
            assert ("confirmed_relations" in http_pack) == ("confirmed_relations" in mcp_pack) == enabled
            assert ("hints" in http_pack) == ("hints" in mcp_pack) == enabled
            ranked, links, hints, invalid = signature(http_pack, case, ids, allowed)
            assert (ranked, links, hints, invalid) == signature(mcp_pack, case, ids, allowed), case["id"]
            label = "B" if enabled else "A"
            context = set(ranked) | {pair[1] for pair, _, _, valid in links if valid}
            ranking = classify(expected, set(ranked))
            final = classify(expected, context)
            stats[f"{label}.top3.{ranking}"] += 1
            stats[f"{label}.contexto.{final}"] += 1
            stats[f"{label}.vinculos"] += len(links)
            stats[f"{label}.indevidos"] += invalid
            stats[f"{label}.pistas"] += len(hints)
            result[label] = dict(top3=ranked, contexto=sorted(context), ranking=ranking, final=final,
                                 vinculos=links, pistas=hints, indevidos=invalid)
        assert result["A"]["top3"] == result["B"]["top3"], case["id"]
        print(json.dumps(result, ensure_ascii=False))
    print(json.dumps({"totais": totals}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suplemento", action="store_true", help="Roda cenário separado de 312 eventos")
    args = parser.parse_args()
    url = os.environ["MEMORY_TEST_URL"].rstrip("/")
    key = os.environ["MEMORY_TEST_KEY"]
    other = os.environ["MEMORY_TEST_OTHER_KEY"]
    if urlsplit(url).hostname not in {"localhost", "127.0.0.1", "::1"} or key == other:
        parser.error("Use API local isolada com dois tenants distintos.")
    events = all_events()
    assert len(events) == 311
    kinds = Counter(event["kind"] for event in events)
    print(json.dumps({"inventario": {"eventos": len(events), "tipos": kinds,
        "substituicoes": sum(bool(e["previous"]) for e in events),
        "registros_com_referencias": sum(bool(e.get("related")) for e in events),
        "referencias_genericas": sum(len(e.get("related", [])) for e in events)}}, ensure_ascii=False))
    namespace = "ab-review-" + uuid4().hex[:12]
    cases = [(group, case) for group, filename in GROUPS.items() for case in fixture(filename)]
    allowed = {}
    supplement = fixture("revisao-ab-suplemento.json") if args.suplemento else None
    if supplement:
        events.append(supplement["event"])
        cases = [("original_repetido", case) for _, case in cases if case["id"] == "Q02"]
        cases += [("suplemento", case) for case in supplement["cases"]]
    items = [case for _, case in cases]

    with (
        httpx.Client(base_url=f"{url}/v1/{namespace}", headers={"Authorization": f"Bearer {key}"}, timeout=30) as primary,
        httpx.Client(base_url=f"{url}/v1/{namespace}", headers={"Authorization": f"Bearer {other}"}, timeout=30) as secondary,
    ):
        ids = load_and_check(primary, secondary, events)
        if supplement:
            origin = supplement["event"]["id"]
            target = supplement["target"]
            quote = supplement["quote"]
            declaration = {"origin_id": ids[origin], "target_id": ids[target],
                           "evidence_source": origin, "evidence_quote": quote}
            entity = supplement["event"]["entity"]
            path = f"/review/{entity}"
            assert secondary.post(path, json=declaration).status_code == 404
            assert primary.post(f"{url}/v1/isolated-{namespace}{path}", json=declaration).status_code == 404
            assert request(primary, "POST", path, json=declaration)["changed"] is True
            assert request(primary, "POST", path, json=declaration)["changed"] is False
            allowed[origin, target] = quote
        print(json.dumps({"vinculos_confirmados": [
            {"origem": origin, "destino": target, "citacao": quote}
            for (origin, target), quote in allowed.items()
        ]}, ensure_ascii=False))
        http_runs = {
            enabled: [request(primary, "POST", "/search",
                              json=dict(search_args(case), include_review=enabled)) for case in items]
            for enabled in (False, True)
        }
        for path, client in (("/search", secondary), (f"{url}/v1/isolated-{namespace}/search", primary)):
            probe = request(client, "POST", path, json={
                "query": "rollback AuthKit", "history": True, "include_review": True,
            })
            assert not any(probe[field] for field in ("memories", "confirmed_relations", "hints"))
    mcp_runs = {
        enabled: asyncio.run(search_mcp(url, key, namespace, items, include_review=enabled))
        for enabled in (False, True)
    }
    compare(cases, http_runs, mcp_runs, ids, allowed)


if __name__ == "__main__":
    main()
