"""Paired lexical/hybrid measurement with real embeddings on synthetic data."""
import asyncio
from collections import Counter, defaultdict
import json
import os
from statistics import median
from time import perf_counter
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from ano_ficticio import all_events, fixture, load_and_check, request, search_args, search_mcp
from etapa2_referencia import declare
from revisao_ab import source_list


def returned_support(pack):
    evidence = pack["evidence"]
    if evidence["status"] != "supported":
        return set()
    item = pack[evidence["field"]][evidence["index"]]
    assert item.get("candidate_origin") != "semantic_only"
    if evidence["mode"] == "causal":
        assert item["relation_type"] == "motivated_by"
        assert item["evidence_source"] and item["evidence_quote"]
        return {item["evidence_source"], *item["target_sources"], *item.get("origin_sources", [])}
    assert item["status"] == "active" and item["lexical"] > 0
    return set(item["sources"])


def paired(url, key, namespace, client, cases, counts, latencies):
    runs = {}
    for mode in ("lexical", "hybrid"):
        variants = [dict(case, options=dict(case["options"], candidate_mode=mode)) for case in cases]
        packs = []
        for case in variants:
            args = search_args(case)
            start = perf_counter()
            pack = request(client, "POST", "/search", json=args)
            latencies[mode].append((perf_counter() - start) * 1000)
            pool = request(client, "POST", "/search", json=dict(args, limit=50, char_budget=40000))
            packs.append((pack, pool))
        mcp = asyncio.run(search_mcp(url, key, namespace, variants))
        for (pack, _), tool in zip(packs, mcp, strict=True):
            for field in ("memories", "evidence", "confirmed_relations", "hints", "hybrid"):
                assert pack.get(field) == tool.get(field), field
        runs[mode] = packs

    for case, (plain, plain_pool), (hybrid, hybrid_pool) in zip(
        cases, runs["lexical"], runs["hybrid"], strict=True,
    ):
        assert "hybrid" not in plain and hybrid["hybrid"]["status"] == "used"
        assert plain["memories"] == hybrid["memories"][:len(plain["memories"])]
        for field in ("evidence", "confirmed_relations", "hints"):
            assert plain.get(field) == hybrid.get(field)
        expected = set(case["sources"])
        row = {"id": case["id"], "esperadas": sorted(expected)}
        for mode, pack, wider in (("lexical", plain, plain_pool), ("hybrid", hybrid, hybrid_pool)):
            stats = counts[mode]
            ranked = source_list(pack["memories"])
            pool = source_list(wider["memories"])
            support = returned_support(pack)
            extra = [item for item in pack["memories"] if item.get("candidate_origin") == "semantic_only"]
            assert not set(ranked + pool) & {"OUTRO-01", "OUTRO-NAMESPACE"}
            if not case["history"]:
                assert all(item["status"] == "active" for item in pack["memories"])
            stats["positivos_recuperacao"] += bool(expected)
            stats["negativos_recuperacao"] += not expected
            stats["top3_completo"] += bool(expected) and expected <= set(ranked)
            stats["pool50_completo"] += bool(expected) and expected <= set(pool)
            stats["fontes_pool50_encontradas"] += len(expected & set(pool))
            stats["fontes_pool50_esperadas"] += len(expected)
            stats["contexto_completo"] += bool(expected) and expected <= (set(ranked) | support)
            stats["negativos_com_candidatos"] += not expected and bool(ranked)
            stats["apoio_indevido"] += not case["expected_support"] and bool(support)
            stats["abstencao_indevida"] += case["expected_support"] and not support
            stats["apoios_citados"] += bool(support)
            stats["apoios_sem_fonte"] += pack["evidence"]["status"] == "supported" and not support
            stats["semanticos_adicionados_top3"] += len(extra)
            row[mode] = {"top3": ranked, "disponiveis50": pool, "evidencia": pack["evidence"],
                         "fontes_apoio": sorted(support), "semanticos": source_list(extra)}
        print(json.dumps(row, ensure_ascii=False), flush=True)


def fallback_checks(url, key, namespace, case, expected):
    for env, status in (("MEMORY_TEST_DISABLED_URL", "lexical_fallback_disabled"),
                        ("MEMORY_TEST_UNAVAILABLE_URL", "lexical_fallback_unavailable"),
                        ("MEMORY_TEST_DIMENSION_URL", "lexical_fallback_unavailable")):
        endpoint = os.environ.get(env)
        if endpoint is None:
            continue
        assert urlsplit(endpoint).hostname in {"localhost", "127.0.0.1", "::1"}
        with httpx.Client(base_url=f"{endpoint}/v1/{namespace}", timeout=30,
                          headers={"Authorization": f"Bearer {key}"}) as client:
            args = dict(search_args(case), candidate_mode="hybrid")
            pack = request(client, "POST", "/search", json=args)
            assert pack["hybrid"]["status"] == status and pack["hybrid"]["semantic_candidates"] == 0
            assert pack["memories"] == expected["memories"] and pack["evidence"] == expected["evidence"]
            tool, = asyncio.run(search_mcp(endpoint, key, namespace, [
                dict(case, options=dict(case["options"], candidate_mode="hybrid"))
            ]))
            assert pack["hybrid"] == tool["hybrid"] and pack["memories"] == tool["memories"]
            assert pack["evidence"] == tool["evidence"]
            # An explicit write requesting embeddings fails, but an ordinary write still succeeds.
            body = {"entity": "test-fallback", "content": "ordinary local synthetic write"}
            assert client.post("/memories", json=dict(body, index_embedding=True)).status_code == 503
            request(client, "POST", "/memories", json=body)
            print(json.dumps({"fallback": env, "status": status, "transports": ["HTTP", "MCP"]}))


def main():
    url = os.environ["MEMORY_TEST_URL"].rstrip("/")
    key, other = os.environ["MEMORY_TEST_KEY"], os.environ["MEMORY_TEST_OTHER_KEY"]
    assert urlsplit(url).hostname in {"localhost", "127.0.0.1", "::1"} and key != other
    events = all_events()
    assert len(events) == 311
    cases = fixture("perguntas-hibrido.json")
    supplement = fixture("perguntas-referencia.json")
    counts = defaultdict(Counter)
    latencies = defaultdict(list)

    for supplemental in (False, True):
        namespace = "stage3-" + uuid4().hex[:12]
        base_url = f"{url}/v1/{namespace}"
        headers = {"Authorization": f"Bearer {key}"}
        with (
            httpx.Client(base_url=base_url, headers=headers, timeout=30) as client,
            httpx.Client(base_url=base_url, headers={"Authorization": f"Bearer {other}"}, timeout=30) as shadow,
            httpx.Client(base_url=base_url + "-other", headers=headers, timeout=30) as isolated,
        ):
            sample = events
            if supplemental:
                sample = [
                    dict(event, causal_reference=supplement["reference"]) if event["id"] == "L04" else event
                    for event in events
                ] + [supplement["note"]]
            ids = load_and_check(client, shadow, sample, index_embedding=True)
            if supplemental:
                declare(client, ids[supplement["note"]["id"]], ids["L03"],
                        supplement["reference"], supplement["quote"])
            scoped = [
                dict(case, options={"evidence_mode": case["mode"],
                                    "evidence_origin_id": ids[case["origin"]],
                                    "evidence_target_id": ids.get(case.get("target"))})
                for case in cases if case.get("supplement", False) == supplemental
            ]
            if not supplemental:
                private_content = "levantamento de óbitos de flamingos em uma ilha vulcânica fictícia"
                request(isolated, "POST", "/memories", json={
                    "entity": "isolation-probe", "content": private_content,
                    "sources": ["OUTRO-NAMESPACE"], "index_embedding": True,
                })
                owner_args = {"query": private_content, "candidate_mode": "hybrid", "entity": "isolation-probe"}
                assert source_list(request(isolated, "POST", "/search", json=owner_args)["memories"]) == [
                    "OUTRO-NAMESPACE"
                ]
                assert request(client, "POST", "/search", json=owner_args)["memories"] == []
                case = next(case for case in scoped if case["id"] == "B09")
                baseline = request(client, "POST", "/search", json=search_args(case))
                fallback_checks(url, key, namespace, case, baseline)
            paired(url, key, namespace, client, scoped, counts, latencies)
    print(json.dumps({"totais": counts, "mediana_http_ms": {
        mode: round(median(values), 1) for mode, values in latencies.items()
    }}, ensure_ascii=False))


if __name__ == "__main__":
    main()
