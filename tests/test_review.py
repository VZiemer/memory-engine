"""Audit fixture for explicit causality versus a contextual hint."""

import asyncio
import json
import os
import sys
from uuid import uuid4

import httpx
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


pytestmark = pytest.mark.skipif(not os.getenv("MEMORY_TEST_URL"), reason="API not configured")


def test_on_demand_review():
    api = os.environ["MEMORY_TEST_URL"]
    namespace = "review-" + uuid4().hex
    base = f"{api}/v1/{namespace}"
    key = os.environ["MEMORY_TEST_KEY"]
    auth = {"Authorization": f"Bearer {key}"}
    other_auth = {"Authorization": "Bearer " + os.environ["MEMORY_TEST_OTHER_KEY"]}
    quote = "Rollback Âmbar motivado pelo loop de renovação em duas abas."
    with httpx.Client(base_url=base, headers=auth, timeout=30) as client:
        def write(content, kind, source, path="/memories", **kwargs):
            body = {"entity": "login", "content": content, "kind": kind,
                    "sources": [source], "tags": ["sessão"]}
            return client.post(path, json=body, **kwargs).raise_for_status().json()["id"]

        cause = write("Loop de renovação em duas abas.", "incident", "INC-FICT-01")
        nearby = write("Campo perde o foco durante autenticação.", "incident", "ADR-FICT-01")
        decision = write(quote, "decision", "ADR-FICT-01")
        foreign_tenant = write("Incidente externo fictício.", "incident", "OUT-T", headers=other_auth)
        foreign_namespace = write("Incidente isolado fictício.", "incident", "OUT-N",
                                  path=f"{api}/v1/other-{namespace}/memories")
        declaration = {"origin_id": decision, "target_id": cause,
                       "evidence_source": "ADR-FICT-01", "evidence_quote": quote}
        for outside in (foreign_namespace, foreign_tenant, str(uuid4())):
            assert client.post("/review/login", json=dict(declaration, target_id=outside)).status_code == 404
            assert client.post("/review/login", json=dict(declaration, origin_id=outside)).status_code == 404
        assert client.post("/review/login", json=declaration, headers=other_auth).status_code == 404
        assert client.post("/review/products", json=declaration).status_code == 404
        assert client.post("/review/login", json=dict(declaration, evidence_source="OUT-T")).status_code == 422
        assert client.post("/review/login", json=dict(declaration, evidence_quote="Wrong quote.")).status_code == 422

        query = {"query": "Âmbar", "include_review": True}
        before = client.post("/search", json=query).raise_for_status().json()
        assert before["confirmed_relations"] == []
        undeclared = client.post("/search", json=dict(
            query, evidence_mode="causal", evidence_origin_id=decision, evidence_target_id=cause,
        )).raise_for_status().json()
        assert undeclared["evidence"]["reason"] == "no_support_in_context"
        first = client.post("/review/login", json=declaration).raise_for_status().json()
        second = client.post("/review/login", json=declaration).raise_for_status().json()
        assert first.pop("changed") is True
        assert second.pop("changed") is False
        assert first == second
        assert client.post("/review/login", json=dict(declaration, evidence_quote="Rollback Âmbar")).status_code == 422
        pack = client.post("/search", json=query).raise_for_status().json()
        assert [row["id"] for row in pack["memories"]] == [decision]
        link, = pack["confirmed_relations"]
        assert (link["origin_id"], link["target_id"]) == (decision, cause)
        assert link["relation_type"] == "motivated_by"
        assert link["evidence_source"] == "ADR-FICT-01"
        assert link["evidence_quote"] == quote
        hint, = pack["hints"]
        assert hint["id"] == nearby and hint["status_of_suggestion"] == "unconfirmed"
        assert hint["reason"] == "same_entity_and_shared_tags"
        assert hint["shared_tags"] == ["sessão"]
        for mode in ({"query": "quasar biométrico", "entity": "login"}, {"query": "quasar biométrico"}):
            empty = client.post("/search", json=dict(mode, include_review=True)).raise_for_status().json()
            assert empty["confirmed_relations"] == empty["hints"] == []
        causal = {"query": "Âmbar", "evidence_mode": "causal",
                  "evidence_origin_id": decision, "evidence_target_id": cause}
        supported = client.post("/search", json=causal).raise_for_status().json()
        assert supported["evidence"] == {
            "mode": "causal", "status": "supported", "field": "confirmed_relations", "index": 0
        }
        for target in (nearby, foreign_tenant, foreign_namespace, None):
            unsupported = client.post("/search", json=dict(causal, evidence_target_id=target))
            checked = unsupported.raise_for_status().json()
            assert checked["evidence"]["status"] == "abstained"
            assert checked["confirmed_relations"] == []
            assert [row["id"] for row in checked["memories"]] == [decision]
            assert checked["hints"][0]["id"] == nearby
        budgeted = client.post("/search", json=dict(causal, char_budget=256)).raise_for_status().json()
        assert budgeted["evidence"]["status"] == "abstained"
        assert budgeted["confirmed_relations"] == []
        current_check = {"query": "Âmbar", "history": True, "evidence_mode": "current",
                         "evidence_origin_id": decision}
        current_pack = client.post("/search", json=current_check).raise_for_status().json()
        assert current_pack["evidence"]["field"] == "memories"
        assert current_pack["evidence"]["status"] == "supported"
        small = client.post("/search", json=dict(query, char_budget=256)).raise_for_status().json()
        assert small["confirmed_relations"] == small["hints"] == []
        plain = client.post("/search", json={"query": "Âmbar"}).raise_for_status().json()
        assert "confirmed_relations" not in plain and "hints" not in plain
        asyncio.run(check_mcp(api, key, namespace, declaration, cause, nearby))

        write("Correção aplicada ao loop.", "lesson", "FIX-FICT", f"/memories/{cause}/supersede")
        write("Foco corrigido.", "lesson", "FIX-FOCUS", f"/memories/{nearby}/supersede")
        current = client.post("/search", json=query).raise_for_status().json()
        assert current["confirmed_relations"] == current["hints"] == []
        history = client.post("/search", json=dict(query, history=True)).raise_for_status().json()
        assert history["confirmed_relations"][0]["target_status"] == "superseded"
        assert history["hints"][0]["status"] == "superseded"
        write("Nova decisão de login.", "decision", "ADR-FICT-02", f"/memories/{decision}/supersede")
        old_pack = client.post("/search", json=current_check).raise_for_status().json()
        assert old_pack["memories"][0]["status"] == "superseded"
        assert old_pack["evidence"]["status"] == "abstained"


async def check_mcp(api, key, namespace, declaration, cause, nearby):
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "memory_engine.interfaces.mcp_server"],
        env={"MEMORY_API_URL": api, "MEMORY_API_KEY": key, "MEMORY_NAMESPACE": namespace},
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
        await client.initialize()
        confirmed = await client.call_tool("memory_confirm_relation", {"entity": "login", **{k: v for k, v in declaration.items() if k != "relation_type"}})
        assert not confirmed.isError
        assert json.loads(confirmed.content[0].text)["changed"] is False
        result = await client.call_tool("context_build", {"query": "Âmbar", "include_review": True})
        assert not result.isError
        pack = json.loads(result.content[0].text)
        assert [item["target_id"] for item in pack["confirmed_relations"]] == [cause]
        assert [item["id"] for item in pack["hints"]] == [nearby]
