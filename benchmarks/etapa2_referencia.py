"""Stage 2 local HTTP/MCP checks; frozen cases and supplements stay separate."""
import asyncio
from collections import Counter
from contextlib import ExitStack
import json
import os
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from ano_ficticio import all_events, fixture, load_and_check, request, search_args, search_mcp
from revisao_ab import source_list


def clients(stack, url, key, other, namespace):
    return tuple(
        stack.enter_context(httpx.Client(base_url=f"{url}/v1/{ns}", timeout=30,
                                        headers={"Authorization": f"Bearer {token}"}))
        for ns, token in ((namespace, key), (namespace, other), (namespace + "-other", key))
    )


def declare(client, origin, target, reference, quote):
    return request(client, "POST", "/review/login", json={
        "origin_id": origin, "target_id": target, "evidence_source": reference, "evidence_quote": quote,
    })


def compare(url, key, namespace, client, cases, totals):
    plain = [request(client, "POST", "/search", json=search_args(dict(case, options={}))) for case in cases]
    supported = [request(client, "POST", "/search", json=search_args(case)) for case in cases]
    mcp = asyncio.run(search_mcp(url, key, namespace, cases))
    observations = {}
    for case, before, after, tool in zip(cases, plain, supported, mcp, strict=True):
        assert before["memories"] == after["memories"]
        assert before["stats"]["candidates"] == after["stats"]["candidates"]
        for field in ("evidence", "confirmed_relations", "hints", "memories"):
            assert after[field] == tool[field], (case["id"], field)
        ranked = source_list(after["memories"])
        evidence = after["evidence"]
        outcome = evidence["status"]
        expected = case["expected"]
        links = after["confirmed_relations"]
        supported_sources = set()
        unsupported_claim = False
        if outcome == "supported":
            link, = links
            assert evidence["field"] == "confirmed_relations" and evidence["index"] == 0
            assert link["origin_id"] == case["options"]["evidence_origin_id"]
            assert link["target_id"] == case["options"]["evidence_target_id"]
            assert link["relation_type"] == "motivated_by" and link["confirmation"] == "declared"
            assert link["provenance"] == "exact_reference"
            assert link["evidence_quote"] == case.get("quote")
            supported_sources = {*link["origin_sources"], link["evidence_source"], *link["target_sources"]}
            unsupported_claim = not (link["evidence_source"] and link["evidence_quote"])
        else:
            assert links == []
        wanted = set(case.get("sources", []))
        context = set(ranked) | supported_sources
        totals["positivos"] += expected == "supported"
        totals["negativos"] += expected == "abstained"
        totals["top3_completo"] += bool(wanted) and wanted <= set(ranked)
        totals["contexto_completo"] += bool(wanted) and wanted <= context
        totals["negativos_com_candidatos"] += expected == "abstained" and bool(ranked)
        totals["afirmacoes_com_fonte"] += outcome == "supported" and not unsupported_claim
        totals["afirmacoes_sem_fonte"] += unsupported_claim
        totals["apoio_indevido"] += expected == "abstained" and outcome == "supported"
        totals["abstencoes_indevidas"] += expected == "supported" and outcome == "abstained"
        totals["pistas"] += len(after["hints"])
        observations[case["id"]] = ranked, after["stats"]["candidates"], outcome
        print(json.dumps({"id": case["id"], "esperado": expected,
                          "candidatos": after["stats"]["candidates"], "top3": ranked,
                          "contexto": sorted(context), "evidencia": evidence,
                          "pistas": source_list(after["hints"]),
                          "citacao": links[0]["evidence_quote"] if links else None}, ensure_ascii=False))
        assert outcome == expected, case["id"]
        if wanted:
            assert wanted <= context, case["id"]
    return observations


def scoped(case, origin_id, target_id):
    return dict(case, options={"evidence_mode": "causal",
                               "evidence_origin_id": origin_id, "evidence_target_id": target_id})


def main():
    url = os.environ["MEMORY_TEST_URL"].rstrip("/")
    key, other = os.environ["MEMORY_TEST_KEY"], os.environ["MEMORY_TEST_OTHER_KEY"]
    assert urlsplit(url).hostname in {"localhost", "127.0.0.1", "::1"} and key != other
    spec = fixture("perguntas-referencia.json")
    q02 = next(case for case in fixture("perguntas.json") if case["id"] == "Q02")
    events = all_events()
    assert len(events) == 311
    totals = Counter()
    for scenario in ("frozen", "supplement"):
        namespace = "stage2-" + uuid4().hex[:12]
        with ExitStack() as stack:
            primary, secondary, _ = clients(stack, url, key, other, namespace)
            sample = events
            if scenario == "supplement":
                sample = [
                    dict(event, causal_reference=spec["reference"]) if event["id"] == "L04" else event
                    for event in events
                ] + [spec["note"]]
            ids = load_and_check(primary, secondary, sample)
            if scenario == "supplement":
                declare(primary, ids[spec["note"]["id"]], ids["L03"], spec["reference"], spec["quote"])
            cases = [
                scoped(dict({**q02, **case}, quote=spec["quote"], sources=case.get("sources", [])), ids[case["origin"]], ids[case["target"]])
                for case in spec["cases"] if case["scenario"] == scenario
            ]
            report = compare(url, key, namespace, primary, cases, totals)
            if scenario == "frozen":
                original = report["R01"]
            else:
                improved = report["R02"]
                assert original[:2] == improved[:2] and improved[0] == ["L04"]

    namespace = "stage2-probes-" + uuid4().hex[:12]
    with ExitStack() as stack:
        primary, secondary, outside = clients(stack, url, key, other, namespace)
        probes = [build_probe(case, primary, secondary, outside) for case in spec["probes"]]
        compare(url, key, namespace, primary, probes, totals)
        positive = probes[0]
        small = request(primary, "POST", "/search", json=dict(search_args(positive), char_budget=256))
        assert small["evidence"]["status"] == "abstained" and small["confirmed_relations"] == []
    print(json.dumps({"totais": totals}, ensure_ascii=False))


def write(client, content, kind, source, reference=None):
    return request(client, "POST", "/memories", json={
        "entity": "login", "content": content, "kind": kind,
        "sources": [source], "causal_reference": reference,
    })["id"]


def build_probe(case, primary, secondary, outside):
    setup = case["setup"]
    source = "ORIG-" + case["id"]
    ref = case["reference"]
    anchor_ref = None if setup == "generic" else ref
    content = f"Rollback {case['token']} aprovado."
    if setup == "generic":
        content += f" Referência relacionada: {ref}."
    anchor = write(primary, content, "decision", source, anchor_ref)
    cause_source = "INC-" + case["id"]
    target = write(primary, "Erro de sincronização da sessão.", "incident", cause_source)
    quote = "A decisão citada decorreu do erro de sincronização registrado."
    if setup != "broken":
        owner = {"tenant": secondary, "namespace": outside}.get(setup, primary)
        note_ref = ref + "-extra" if setup == "prefix" else ref
        note = write(owner, quote, "decision", note_ref, source if setup == "cycle" else None)
        if setup in {"verified", "collision", "prefix", "generic"}:
            declare(primary, note, target, note_ref, quote)
        if setup == "collision":
            write(primary, "Discussão de interface, sem declaração causal.", "fact", ref)
        if setup in {"tenant", "namespace"}:
            remote_target = write(owner, "Erro de sincronização da sessão.", "incident", cause_source)
            declare(owner, note, remote_target, ref, quote)
    expected_sources = [source, ref, cause_source] if case["expected"] == "supported" else []
    return scoped(dict(case, query=case["token"], history=False,
                       sources=expected_sources, quote=quote), anchor, target)


if __name__ == "__main__":
    main()
