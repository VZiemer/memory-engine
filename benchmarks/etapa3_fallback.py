"""Fallback and mixed-dimension probes in a fresh isolated test namespace."""
import json
import os
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from sqlalchemy import create_engine, text

from ano_ficticio import all_events, event_content, request, search_args
from etapa3_hibrido import fallback_checks
from revisao_ab import source_list


def main():
    url = os.environ["MEMORY_TEST_URL"].rstrip("/")
    db_url = os.environ["DATABASE_URL"]
    key = os.environ["MEMORY_TEST_KEY"]
    if any(urlsplit(value).hostname not in {"127.0.0.1", "localhost", "::1"} for value in (url, db_url)):
        raise SystemExit("Use a disposable local database and API.")
    tenant = json.loads(os.environ["MEMORY_API_KEYS"])[key]
    namespace = "stage3-fallback-" + uuid4().hex
    base = f"{url}/v1/{namespace}"
    with httpx.Client(base_url=base, headers={"Authorization": f"Bearer {key}"}, timeout=30) as client:
        first = request(client, "POST", "/memories", json={
            "entity": "finance", "kind": "decision", "index_embedding": True,
            "content": "Limite zingiber de vinte minutos.", "sources": ["TEST-FALLBACK"],
        })
        incompatible = request(client, "POST", "/memories", json={
            "entity": "finance", "content": "Catálogo de desenhos de salmão.", "sources": ["TEST-BAD-DIM"],
        })
        with create_engine(db_url).begin() as db:
            result = db.execute(text("""
                UPDATE memories SET embedding=CAST('[1,0]' AS vector), embedding_model='bge-m3'
                WHERE tenant=:tenant AND namespace=:ns AND id=:id
            """), {"tenant": tenant, "ns": namespace, "id": incompatible["id"]})
            assert result.rowcount == 1
        case = {"query": "zingiber", "history": False, "id": "fallback",
                "options": {"evidence_mode": "current", "evidence_origin_id": first["id"]}}
        baseline = request(client, "POST", "/search", json=search_args(case))
        assert baseline["evidence"]["status"] == "supported"
        healthy = request(client, "POST", "/search", json=dict(search_args(case), candidate_mode="hybrid"))
        assert healthy["hybrid"]["status"] == "used" and "TEST-BAD-DIM" not in source_list(healthy["memories"])
        assert healthy["evidence"] == baseline["evidence"]
        print(json.dumps({"vetor_persistido_incompativel": "ignorado", "dimensao_injetada": 2}))
        fallback_checks(url, key, namespace, case, baseline)

        sale = next(event for event in all_events() if event["id"] == "V05")
        request(client, "POST", "/memories", json={
            "entity": "sales", "content": event_content(sale),
            "sources": ["PRIVATE-SEMANTIC"], "index_embedding": True,
        })
        query = {"query": "Em quanto tempo posso desfazer uma compra já aprovada?",
                 "candidate_mode": "hybrid", "limit": 3}
        own = request(client, "POST", "/search", json=query)
        assert [(row["sources"], row.get("candidate_origin")) for row in own["memories"]] == [
            (["PRIVATE-SEMANTIC"], "semantic_only")
        ]
        other_key = os.environ["MEMORY_TEST_OTHER_KEY"]
        assert json.loads(os.environ["MEMORY_API_KEYS"])[other_key] != tenant
        for scope, token in ((namespace, other_key), (namespace + "-other", key)):
            with httpx.Client(base_url=f"{url}/v1/{scope}", timeout=30,
                              headers={"Authorization": f"Bearer {token}"}) as foreign:
                pack = request(foreign, "POST", "/search", json=query)
                assert pack["memories"] == [] and pack["hybrid"]["semantic_candidates"] == 0
        print(json.dumps({"isolamento_por_candidato_semantico": ["tenant", "namespace"]}))


if __name__ == "__main__":
    main()
