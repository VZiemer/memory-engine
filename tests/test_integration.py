"""Requires running Compose. Set MEMORY_TEST_URL and MEMORY_TEST_KEY explicitly."""
import os
from uuid import uuid4
import pytest
import httpx

@pytest.mark.skipif(not os.getenv('MEMORY_TEST_URL'),reason='Compose not enabled')
def test_memory_lifecycle():
    ns='test-'+str(uuid4())
    base=os.environ['MEMORY_TEST_URL']+'/v1/'+ns
    h={'Authorization':'Bearer '+os.environ['MEMORY_TEST_KEY']}
    def post(path,data=None):
        r=httpx.post(base+path,json=data,headers=h,timeout=90); r.raise_for_status(); return r.json()
    old=post('/memories',{'entity':'login','content':'Use library X','kind':'decision','tags':['auth']})
    new=post('/memories/'+old['id']+'/supersede',{'entity':'login','content':'Use library Y','kind':'decision','tags':['auth']})
    search=post('/search',{'query':'login','entity':'login'})
    assert [x['id'] for x in search['memories']]==[new['id']]
    post('/feedback',{'retrieval_id':search['retrieval_id'],'memory_id':new['id'],'rating':'helpful'})
    hist=httpx.get(base+'/history/login',headers=h); hist.raise_for_status()
    assert [x['status'] for x in hist.json()]==['superseded','active']
    assert post('/consolidate/login')['changed'] is True
    assert post('/consolidate/login')['changed'] is False
    unauthorized=httpx.post(base+'/search',json={'query':'login'})
    assert unauthorized.status_code==401

@pytest.mark.skipif(not os.getenv("MEMORY_TEST_URL"), reason="API not configured")
def test_tenant_isolation():
    namespace = "isolation-" + str(uuid4())
    url = os.environ["MEMORY_TEST_URL"] + "/v1/" + namespace
    data = {"entity": "login", "content": "Example library X"}
    with httpx.Client(base_url=url, timeout=30) as client:
        a, b = [
            {"Authorization": "Bearer " + os.environ[key]}
            for key in ("MEMORY_TEST_KEY", "MEMORY_TEST_OTHER_KEY")
        ]
        created = client.post("/memories", headers=a, json=data).raise_for_status().json()
        memory_id = created["id"]
        query = {"query": "library", "entity": "login"}
        pack = client.post("/search", headers=a, json=query).raise_for_status().json()
        assert [r["id"] for r in pack["memories"]] == [memory_id]
        assert float(pack["memories"][0]["feedback_boost"]) == 0
        other = client.post("/search", headers=b, json=query).raise_for_status().json()
        assert other["memories"] == []
        assert client.get("/history/login", headers=b).raise_for_status().json() == []
        assert client.post(f"/memories/{memory_id}/supersede", headers=b, json=data).status_code == 404
        for retrieval in (pack, other):
            payload = {"memory_id": memory_id, "rating": "helpful", "retrieval_id": retrieval["retrieval_id"]}
            assert client.post("/feedback", headers=b, json=payload).status_code == 404
        history = client.get("/history/login", headers=a).raise_for_status().json()
        assert [(r["id"], r["status"]) for r in history] == [(memory_id, "active")]

@pytest.mark.skipif(not os.getenv("MEMORY_TEST_URL"), reason="API not configured")
def test_portuguese_overlap_preserves_exact_and_history():
    url = os.environ["MEMORY_TEST_URL"] + "/v1/overlap-" + uuid4().hex
    headers = {"Authorization": "Bearer " + os.environ["MEMORY_TEST_KEY"]}
    with httpx.Client(base_url=url, headers=headers, timeout=30) as client:
        old = client.post("/memories", json={
            "entity": "payments", "content": "Cancelamento de venda até 48 horas após confirmação.",
        }).raise_for_status().json()
        new = client.post(f"/memories/{old['id']}/supersede", json={
            "entity": "payments", "content": "Cancelamento de venda até 24 horas após confirmação via StripeSDK.",
        }).raise_for_status().json()

        def ids(query, history=False):
            response = client.post("/search", json={"query": query, "history": history})
            return {row["id"] for row in response.raise_for_status().json()["memories"]}

        assert ids("Qual o prazo para cancelar uma venda confirmada?") == {new["id"]}
        assert ids("cancelar venda", history=True) == {new["id"], old["id"]}
        assert ids("StripeSDK") == {new["id"]}
        assert ids("venda por biometria facial") == set()
        assert ids("o e de") == set()
