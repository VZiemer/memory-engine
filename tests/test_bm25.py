"""BM25 formula and filtered document statistics against the local test database."""
import json
import math
import os
from uuid import UUID, uuid4

import httpx
import pytest

from memory_engine.adapters.postgres import PostgresStorage
from memory_engine.domain.models import Scope, SearchInput


@pytest.mark.skipif(not os.getenv("MEMORY_TEST_URL") or not os.getenv("DATABASE_URL"),
                    reason="Isolated API and database not configured")
def test_bm25_formula_scope_history_and_exact_id():
    url = os.environ["MEMORY_TEST_URL"]
    key, other = os.environ["MEMORY_TEST_KEY"], os.environ["MEMORY_TEST_OTHER_KEY"]
    import json
    mapping = json.loads(os.environ["MEMORY_API_KEYS"])
    namespace = "bm25-test-" + uuid4().hex
    scope = Scope(tenant=mapping[key], namespace=namespace)
    storage = PostgresStorage(os.environ["DATABASE_URL"])

    with httpx.Client(base_url=f"{url}/v1/{namespace}", timeout=30,
                      headers={"Authorization": f"Bearer {key}"}) as client:
        def write(content, *, entity="formula", path="/memories", sources=None, **kwargs):
            body = {"entity": entity, "content": content, "sources": sources or []}
            return UUID(client.post(path, json=body, **kwargs).raise_for_status().json()["id"])

        a = write("aurora aurora topo")
        b = write("aurora vale sombra alto baixo")
        write("montanha")
        query = SearchInput(query="aurora", entity="formula")
        ids = [a, b]
        measured = storage.bm25_scores(scope, query, ids)
        idf = math.log1p((3 - 2 + 0.5) / (2 + 0.5))
        expected = {
            doc: idf * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * length / 3))
            for doc, tf, length in ((a, 2, 3), (b, 1, 5))
        }
        assert measured == pytest.approx(expected)
        get = lambda **kwargs: client.post("/search", json={
            "query": "aurora", "entity": "formula", "lexical_ranker": "bm25", **kwargs,
        }).raise_for_status().json()
        result = get()
        assert [row["id"] for row in result["memories"]][:2] == [str(a), str(b)]
        assert result["ranking"]["applied"] == "bm25"
        assert get(query="???")["ranking"]["applied"] == "fts"

        write("aurora aurora", entity="outside")
        foreign = write("aurora aurora aurora", headers={"Authorization": f"Bearer {other}"})
        other_namespace = write("aurora aurora", path=f"{url}/v1/{namespace}-other/memories")
        assert storage.bm25_scores(scope, query, [*ids, foreign, other_namespace]) == pytest.approx(expected)

        replacement = write("oceano", path=f"/memories/{a}/supersede")
        assert a not in storage.bm25_scores(scope, query, [a, b, replacement])
        historical = query.model_copy(update={"history": True})
        historical_scores = storage.bm25_scores(scope, historical, [a, b])
        historic_idf = math.log1p((4 - 2 + 0.5) / (2 + 0.5))
        assert historical_scores[a] == pytest.approx(
            historic_idf * 4.4 / (2 + 1.2 * (0.25 + 0.75 * 3 / 2.5))
        )
        assert str(a) not in {row["id"] for row in get()["memories"]}
        assert str(a) in {row["id"] for row in get(history=True)["memories"]}

        exact = write("Referência ADR-904 para StripeSDK.", entity="ids", sources=["ADR-904"])
        write("Referência ADR-9041 para StripeSDK.", entity="ids")
        technical = get(query="ADR-904 StripeSDK", entity=None)
        assert technical["memories"][0]["id"] == str(exact)

        write("ADR-904 ADR-904 ADR-904", entity="ids", sources=["ADR-OTHER"])
        literal = get(query="ADR-904", entity=None)
        assert literal["ranking"]["exact_source_priority"]
        assert literal["memories"][0]["id"] == str(exact)