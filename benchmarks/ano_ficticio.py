"""Load the fictitious year over HTTP, verify history, and measure blind recall."""
import argparse
import asyncio
import json
import os
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
import sys
from urllib.parse import urlsplit
from uuid import uuid4

import httpx


ROOT = Path(__file__).parent
TOP_K = 3


def fixture(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def all_events():
    original = fixture("ano-ficticio.json")
    extra = [
        json.loads(line)
        for line in (ROOT / "expansao.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    events = sorted([*original, *extra], key=lambda event: (event["date"], event["id"]))
    seen = {}
    coverage = Counter()
    for event in events:
        source = event["id"]
        day = date.fromisoformat(event["date"])
        assert day.year == 2025 and source not in seen
        for parent in event.get("related", []):
            assert parent in seen, (source, parent)
        if event["previous"]:
            assert seen[event["previous"]]["entity"] == event["entity"]
        seen[source] = event
    for event in extra:
        month = date.fromisoformat(event["date"]).month
        module = event["entity"].split("-", 1)[0]
        coverage[month, module] += 1
    assert len(events) >= 300 and len({event["content"] for event in events}) == len(events)
    assert set(coverage) == {
        (month, module)
        for month in range(1, 13)
        for module in ("login", "produtos", "clientes", "vendas")
    }
    assert min(coverage.values()) >= 6
    print(f"Corpus: {len(original)} originais + {len(extra)} novos em {len(coverage)} pares mês/módulo")
    return events


def event_content(event):
    text = f'{event["date"]} | {event["content"]}'
    if refs := event.get("related"):
        text += " [Relacionados: " + ", ".join(refs) + "]"
    return text


def request(client, method, path, **kwargs):
    return client.request(method, path, **kwargs).raise_for_status().json()


def load_and_check(main, other, events, *, index_embedding=False):
    ids = {}
    expected = defaultdict(list)
    for event in events:
        source = event["id"]
        entity = event["entity"]
        data = {
            "entity": entity,
            "kind": event["kind"],
            "content": event_content(event),
            "sources": [source],
            "index_embedding": index_embedding,
        }
        if "causal_reference" in event:
            data["causal_reference"] = event["causal_reference"]
        path = "/memories"
        if event["previous"]:
            path += f'/{ids[event["previous"]]}/supersede'
        ids[source] = request(main, "POST", path, json=data)["id"]
        expected[entity].append(source)

    superseded = {event["previous"] for event in events}
    for entity, sources in expected.items():
        rows = request(main, "GET", f"/history/{entity}")
        assert [row["sources"][0] for row in rows] == sources, entity
        for row in rows:
            source = row["sources"][0]
            event = next(event for event in events if event["id"] == source)
            assert row["id"] == ids[source]
            assert row["content"] == event_content(event)
            assert row["supersedes"] == ids.get(event["previous"])
            assert row["status"] == ("superseded" if source in superseded else "active")
            assert bool(row["valid_until"]) == (source in superseded)

    assert request(other, "GET", "/history/vendas") == []
    shadow = {"entity": "vendas", "content": "Cancelamento venda em 72 horas.", "sources": ["OUTRO-01"], "index_embedding": index_embedding}
    shadow_id = request(other, "POST", "/memories", json=shadow)["id"]
    assert request(other, "POST", "/search", json={"query": "cancelamento venda"})["memories"][0]["id"] == shadow_id
    assert main.post(f"/memories/{shadow_id}/supersede", json=shadow).status_code == 404
    print(f"Estado/histórico/isolamento: OK ({len(events)} eventos, {len(expected)} entidades)")


    return ids


def search_args(case):
    args = {"query": case["query"], "history": case["history"], "limit": TOP_K}
    ranker = os.getenv("MEMORY_TEST_LEXICAL_RANKER")
    if ranker:
        args["lexical_ranker"] = ranker
    return {**args, **case.get("options", {})}


def report(packs, cases, transport):
    hits = positives = passed = negatives = 0
    for case, pack in zip(cases, packs, strict=True):
        found = [source for row in pack["memories"] for source in row["sources"]]
        assert "OUTRO-01" not in found, f"Vazamento de tenant em {case['id']}"
        expected = set(case["sources"])
        if expected:
            positives += 1
            ok = expected.issubset(found)
            hits += ok
        else:
            negatives += 1
            ok = not found
            passed += ok
        print(f"{transport} {case['id']}: {'OK' if ok else 'FALHA'} esperado={sorted(expected)} obtido={found}")
    print(f"{transport}: cobertura completa@{TOP_K} {hits}/{positives}; negativos {passed}/{negatives}")
    return hits == positives and passed == negatives


def report_runs(packs, control, added, held, final, transport):
    control_ok = report(packs[:len(control)], control, transport + " controle")
    added_ok = report(packs[len(control):len(control)+len(added)], added, transport + " expansão")
    held_ok = report(packs[-len(held)-len(final):-len(final)], held, transport + " inéditos")
    final_ok = report(packs[-len(final):], final, transport + " pares finais")
    return control_ok and added_ok and held_ok and final_ok


async def search_mcp(url, key, namespace, cases, *, include_review=None):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "memory_engine.interfaces.mcp_server"],
        env={"MEMORY_API_URL": url, "MEMORY_API_KEY": key, "MEMORY_NAMESPACE": namespace},
    )
    packs = []
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()
        for case in cases:
            args = search_args(case)
            if include_review is not None:
                args["include_review"] = include_review
            result = await client.call_tool("context_build", args)
            if result.isError:
                raise RuntimeError(f"Falha MCP em {case['id']}")
            packs.append(json.loads(result.content[0].text))
    return packs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mcp", action="store_true", help="Repete as buscas pelo MCP stdio")
    parser.add_argument("--strict", action="store_true", help="Falha se qualquer pergunta não atingir o gabarito")
    args = parser.parse_args()
    url = os.environ["MEMORY_TEST_URL"].rstrip("/")
    if urlsplit(url).hostname not in {"localhost", "127.0.0.1", "::1"}:
        parser.error("Use uma API local com banco de teste.")
    key = os.environ["MEMORY_TEST_KEY"]
    other_key = os.environ["MEMORY_TEST_OTHER_KEY"]
    if key == other_key:
        parser.error("Configure chaves de dois tenants distintos.")

    namespace = "benchmark-ano-" + uuid4().hex[:12]
    control = fixture("perguntas.json")
    added = fixture("perguntas-expansao.json")
    held = fixture("perguntas-ineditas.json")
    final = fixture("perguntas-finais.json")
    cases = control + added + held + final
    print(f"Namespace: {namespace}")
    base = f"{url}/v1/{namespace}"
    with (
        httpx.Client(base_url=base, headers={"Authorization": f"Bearer {key}"}, timeout=30) as primary,
        httpx.Client(base_url=base, headers={"Authorization": f"Bearer {other_key}"}, timeout=30) as secondary,
    ):
        load_and_check(primary, secondary, all_events())
        packs = [request(primary, "POST", "/search", json=search_args(case)) for case in cases]
        ok = report_runs(packs, control, added, held, final, "HTTP")
    if args.mcp:
        mcp_packs = asyncio.run(search_mcp(url, key, namespace, cases))
        ok = report_runs(mcp_packs, control, added, held, final, "MCP") and ok
    return int(args.strict and not ok)


if __name__ == "__main__":
    raise SystemExit(main())
