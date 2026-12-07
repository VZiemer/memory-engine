"""Test-only paired measurement of scoped evidence against frozen questions."""
import asyncio
from collections import Counter
import json
import os
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from ano_ficticio import all_events, fixture, load_and_check, request, search_args, search_mcp
from revisao_ab import source_list


def run_scenario(url, key, other, scenario, cases):
    namespace = "stage1-" + uuid4().hex[:12]
    base = f"{url}/v1/{namespace}"
    events = all_events()
    assert len(events) == 311
    note = fixture("revisao-ab-suplemento.json")
    if scenario == "supplement":
        events.append(note["event"])
    with (
        httpx.Client(base_url=base, headers={"Authorization": f"Bearer {key}"}, timeout=30) as main,
        httpx.Client(base_url=base, headers={"Authorization": f"Bearer {other}"}, timeout=30) as shadow,
    ):
        ids = load_and_check(main, shadow, events)
        if scenario == "supplement":
            origin = note["event"]["id"]
            target = note["target"]
            request(main, "POST", "/review/login", json={
                "origin_id": ids[origin], "target_id": ids[target],
                "evidence_source": origin, "evidence_quote": note["quote"],
            })
        scoped = [
            dict(case, options={
                "evidence_mode": case["mode"],
                "evidence_origin_id": ids[case["origin"]],
                "evidence_target_id": ids.get(case.get("target")),
            })
            for case in cases
        ]
        baseline = [request(main, "POST", "/search", json=search_args(case)) for case in cases]
        measured = [request(main, "POST", "/search", json=search_args(case)) for case in scoped]

    mcp = asyncio.run(search_mcp(url, key, namespace, scoped))
    totals = Counter()
    for case, before, after, tool in zip(cases, baseline, measured, mcp, strict=True):
        fields = ("memories", "confirmed_relations", "hints", "evidence")
        assert all(after.get(field) == tool.get(field) for field in fields), case["id"]
        assert "evidence" not in before
        assert before["memories"] == after["memories"]
        assert before["stats"]["candidates"] == after["stats"]["candidates"]
        evidence = after["evidence"]
        found = source_list(after["memories"])
        expected = set(case["sources"])
        support = set()
        supported = evidence["status"] == "supported"
        if supported:
            record = after[evidence["field"]][evidence["index"]]
            if case["mode"] == "causal":
                assert record["target_id"] == ids[case["target"]]
                assert record["origin_id"] == ids[case["origin"]]
                assert record["evidence_quote"] == note["quote"]
                support = {record["evidence_source"], *record["target_sources"]}
            else:
                assert record["status"] == "active" and record["id"] == ids[case["origin"]]
                support = set(record["sources"])

        negative = case["expected"] == "abstained"
        totals["positivos_contrato"] += not negative
        totals["negativos_contrato"] += negative
        totals["top3_completo_em_positivos"] += not negative and expected <= set(found)
        totals["contexto_completo_em_positivos"] += not negative and expected <= (set(found) | support)
        totals["negativos_proximos_com_recuperacao"] += negative and not expected and bool(found)
        totals["negativos_proximos"] += negative and not expected
        totals["apoio_indevido"] += negative and supported
        totals["causa_sem_fonte"] += case["mode"] == "causal" and supported and (negative or support != expected)
        totals["abstencao_indevida"] += not negative and not supported
        totals["apoio_completo"] += not negative and supported and support == expected
        totals["pistas"] += len(after.get("hints", []))
        totals["obsoletos_no_ranking"] += sum(row["status"] == "superseded" for row in after["memories"])
        print(json.dumps({"id": case["id"], "cenario": scenario, "esperado": case["expected"],
                          "candidatos": after["stats"]["candidates"], "top3": found,
                          "evidencia": evidence, "fontes_apoiadas": sorted(support),
                          "pistas": source_list(after.get("hints", [])), "historico": case["history"]},
                         ensure_ascii=False))
    return totals


def main():
    url = os.environ["MEMORY_TEST_URL"].rstrip("/")
    key = os.environ["MEMORY_TEST_KEY"]
    other = os.environ["MEMORY_TEST_OTHER_KEY"]
    assert urlsplit(url).hostname in {"localhost", "127.0.0.1", "::1"} and key != other
    cases = fixture("perguntas-evidencia.json")
    totals = Counter()
    for scenario in ("frozen", "supplement"):
        totals.update(run_scenario(url, key, other, scenario, [
            case for case in cases if case["scenario"] == scenario
        ]))
    print(json.dumps({"totais": totals}, ensure_ascii=False))


if __name__ == "__main__":
    main()
