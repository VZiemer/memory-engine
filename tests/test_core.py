from uuid import uuid4
import pytest
from pydantic import ValidationError
from memory_engine.domain.models import SearchInput, MemoryInput, FeedbackInput
from memory_engine.application.ranking import assemble

def test_budget_and_sensitive_fields():
    row={'id':uuid4(),'content':'hello','tenant':'private','embedding':[1.0]}
    items,chars=assemble([row],1,256)
    assert len(items)==1 and 'embedding' not in items[0] and 'tenant' not in items[0]
    assert chars<=256

def test_oversized_item_skipped():
    items,_=assemble([{'content':'a'*1000},{'content':'short'}],1,256)
    assert items==[{'content':'short'}]

def test_validation():
    with pytest.raises(ValidationError): SearchInput(query='q',limit=100)
    with pytest.raises(ValidationError): MemoryInput(entity='auth',content='',kind='decision')
    with pytest.raises(ValidationError): FeedbackInput(retrieval_id=uuid4(),memory_id=uuid4(),rating='truth')

@pytest.mark.parametrize("vector", [[True, 1], [1], [0, 0], [1e100, 1]])
def test_ollama_rejects_invalid_vectors(monkeypatch, vector):
    from memory_engine.adapters import embeddings
    from memory_engine.ports.storage import EmbeddingUnavailable

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"embeddings": [vector]}

    monkeypatch.setenv("MEMORY_EMBEDDING_DIM", "2")
    monkeypatch.setattr(embeddings.httpx, "post", lambda *args, **kwargs: Response())
    with pytest.raises(EmbeddingUnavailable):
        embeddings.OllamaEmbeddings().embed("synthetic")
