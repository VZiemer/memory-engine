import os
from memory_engine.adapters.postgres import PostgresStorage
from memory_engine.adapters.embeddings import NoEmbeddings, OllamaEmbeddings
from memory_engine.application.service import MemoryService

def build_service():
    provider=os.getenv('MEMORY_EMBEDDING_PROVIDER','none')
    if provider not in {'none','ollama'}: raise ValueError('Unsupported embedding provider')
    return MemoryService(PostgresStorage(os.environ['DATABASE_URL']),OllamaEmbeddings() if provider=='ollama' else NoEmbeddings())
