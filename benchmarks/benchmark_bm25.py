"""Compare FTS and BM25 over the same lexical pool through REST and MCP."""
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
from revisao_ab import GROUPS, source_list


def scoped_case(case, ids):
    if "mode" not in case and "origin" not in case:
        return case
    return dict(case, options={
        "evidence_mode": case.get("mode", "causal"),
        "evidence_origin_id": ids[case["origin"]],
        "evidence_target_id": ids.get(case.get("target")),
    })


def support(pack):
    evidence = pack.get("evidence", {})
    if evidence.get("status") != "supported":
        return []
    row = pack[evidence["field"]][evidence["index"]]
    if evidence["mode"] == "current":
        assert row["status"] == "active" and row["lexical"] > 0 and row["sources"]
        return row["sources"]
    assert row["relation_type"] == "motivated_by" and row["confirmation"] == "declared"
    assert row["evidence_source"] and row["evidence_quote"]
    return [row["evidence_source"], *row["target_sources"], *row.get("origin_sources", [])]


def measure(url, key, namespace, client, cases, summaries, timings):
    modes = ("fts", "bm25")
    variants = {
        mode: [
            dict(case, options=dict(case.get("options", {}), lexical_ranker=mode))
            for _, case in cases
        ] for mode in modes
    }
    runs = {mode: [] for mode in modes}
    by_case = defaultdict(list)
    for index, _ in enumerate(cases):
        for repetition in range(3):
            order = modes if (index + repetition) % 2 == 0 else modes[::-1]
            for mode in order:
                args = search_args(variants[mode][index])
                start = perf_counter()
                pack = request(client, "POST", "/search", json=args)
                elapsed = (perf_counter() - start) * 1000
                timings[mode].append(elapsed)
                by_case[index, mode].append(elapsed)
                if repetition == 0:
                    runs[mode].append(pack)
    for mode in modes:
        mcp = asyncio.run(search_mcp(url, key, namespace, variants[mode]))
        for api, tool in zip(runs[mode], mcp, strict=True):
            for field in ("memories", "ranking", "confirmed_relations", "evidence", "hints"):
                assert api.get(field) == tool.get(field), field

    for index, ((group, case), fts, bm25) in enumerate(zip(cases, runs["fts"], runs["bm25"], strict=True)):
        assert fts["stats"]["candidates"] == bm25["stats"]["candidates"]
        expected = set(case.get("sources", []))
        expected_support = case.get("expected_support")
        if expected_support is None and "expected" in case:
            expected_support = case["expected"] == "supported"
        result = {"grupo": group, "id": case["id"], "esperadas": sorted(expected),
                  "candidatos": fts["stats"]["candidates"], "apoio_esperado": expected_support}
        for mode, pack in zip(modes, (fts, bm25), strict=True):
            seen = source_list(pack["memories"])
            evidence_sources = support(pack)
            final = sorted(set(seen + evidence_sources))
            assert "OUTRO-01" not in final
            if not case["history"]:
                assert all(row["status"] == "active" for row in pack["memories"])
            stats = summaries[group][mode]
            if expected:
                stats["positivos"] += 1
                stats["top3_completo"] += expected <= set(seen)
                stats["contexto_completo"] += expected <= set(final)
            else:
                stats["negativos_recuperacao"] += 1
                stats["negativos_com_candidatos"] += bool(seen)
            if expected_support is not None:
                stats["positivos_apoio"] += expected_support
                stats["negativos_apoio"] += not expected_support
                stats["apoio_indevido"] += not expected_support and bool(evidence_sources)
                stats["abstencao_indevida"] += expected_support and not evidence_sources
                stats["apoios"] += bool(evidence_sources)
            stats["pistas"] += len(pack.get("hints", []))
            stats["bm25_aplicado"] += pack.get("ranking", {}).get("applied") == "bm25"
            result[mode] = dict(top3=seen, contexto=final, evidencias=evidence_sources,
                                ranking=pack.get("ranking"), pistas=source_list(pack.get("hints", [])),
                                mediana_http_ms=round(median(by_case[index, mode]), 2))
        print(json.dumps(result, ensure_ascii=False), flush=True)


def evidence_case(case, ids, reference):
    item = scoped_case(dict({"history": True}, **case), ids)
    if case.get("original"):
        original = next(question for question in fixture("perguntas.json")
                        if question["id"] == case["original"])
        item = {**original, **item, "sources": case.get("sources", [])}
    if case.get("id") == "R02":
        assert set(item["sources"]) == {"L04", reference, "L03"}
    return item


def main():
    url = os.environ["MEMORY_TEST_URL"].rstrip("/")
    key, other = os.environ["MEMORY_TEST_KEY"], os.environ["MEMORY_TEST_OTHER_KEY"]
    assert urlsplit(url).hostname in {"localhost", "127.0.0.1", "::1"} and key != other
    originals = all_events()
    assert len(originals) == 311
    stage1 = fixture("perguntas-evidencia.json")
    stage2 = fixture("perguntas-referencia.json")
    stage3 = fixture("perguntas-hibrido.json")
    supplement1 = fixture("revisao-ab-suplemento.json")
    summaries = defaultdict(lambda: defaultdict(Counter))
    timings = defaultdict(list)

    for scenario in ("frozen", "supplement1", "supplement2"):
        events = originals
        if scenario == "supplement1":
            events = [*originals, supplement1["event"]]
        if scenario == "supplement2":
            events = [dict(event, causal_reference=stage2["reference"]) if event["id"] == "L04"
                      else event for event in originals] + [stage2["note"]]
        namespace = "bm25-" + uuid4().hex[:12]
        base = f"{url}/v1/{namespace}"
        with (
            httpx.Client(base_url=base, headers={"Authorization": f"Bearer {key}"}, timeout=30) as client,
            httpx.Client(base_url=base, headers={"Authorization": f"Bearer {other}"}, timeout=30) as shadow,
        ):
            ids = load_and_check(client, shadow, events)
            if scenario == "supplement1":
                origin = supplement1["event"]["id"]
                declare(client, ids[origin], ids[supplement1["target"]], origin, supplement1["quote"])
            if scenario == "supplement2":
                ref = stage2["reference"]
                declare(client, ids[ref], ids["L03"], ref, stage2["quote"])
            cases = []
            if scenario == "frozen":
                cases += [(group, case) for group, name in GROUPS.items() for case in fixture(name)]
                cases += [("novos", case) for case in fixture("perguntas-bm25.json")]
            if scenario in {"frozen", "supplement1"}:
                cases += [("etapa1", scoped_case(case, ids)) for case in stage1
                          if case["scenario"] == ("supplement" if scenario == "supplement1" else "frozen")]
            if scenario in {"frozen", "supplement2"}:
                cases += [("etapa2", evidence_case(case, ids, stage2["reference"]))
                          for case in stage2["cases"]
                          if case["scenario"] == ("supplement" if scenario == "supplement2" else "frozen")]
                cases += [("etapa3_lexical", scoped_case(case, ids)) for case in stage3
                          if case.get("supplement", False) == (scenario == "supplement2")]
            measure(url, key, namespace, client, cases, summaries, timings)
    print(json.dumps({"totais": summaries, "latencia_http_ms": {
        mode: {"mediana": round(median(values), 2), "chamadas": len(values)}
        for mode, values in timings.items()
    }}, ensure_ascii=False))


if __name__ == "__main__":
    main()
