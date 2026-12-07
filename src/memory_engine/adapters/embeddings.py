import math
import os

import httpx

from memory_engine.ports.storage import EmbeddingUnavailable


class NoEmbeddings:
    model = None

    def embed(self, text: str) -> None:
        return None


class OllamaEmbeddings:
    def __init__(self):
        self.url = os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
        self.model = os.environ.get("OLLAMA_EMBEDDING_MODEL", "nomic-embed-text")
        self.dim = int(os.environ.get("MEMORY_EMBEDDING_DIM", "768"))

    def embed(self, text: str) -> list[float]:
        try:
            response = httpx.post(
                f"{self.url}/api/embed", json={"model": self.model, "input": text}, timeout=10,
            )
            response.raise_for_status()
            vector = response.json()["embeddings"][0]
            if (not isinstance(vector, list) or len(vector) != self.dim
                    or not all(type(x) in (int, float) and math.isfinite(x) and abs(x) <= 3.4e38 for x in vector)
                    or not any(abs(x) >= 1e-38 for x in vector)):
                raise ValueError("Invalid vector")
        except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, OverflowError) as exc:
            raise EmbeddingUnavailable("Embedding provider returned no usable vector") from exc
        return vector
