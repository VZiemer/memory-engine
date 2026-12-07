import json
import os
import secrets
from uuid import UUID
from fastapi import FastAPI, Depends, Header, HTTPException
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from sqlalchemy import text
from memory_engine.domain.models import Scope, MemoryInput, SearchInput, FeedbackInput, RelationInput
from memory_engine.interfaces.bootstrap import build_service
from memory_engine.adapters.telemetry import setup
from memory_engine.ports.storage import EmbeddingUnavailable

setup()
service=build_service()
keys=json.loads(os.environ['MEMORY_API_KEYS'])
if not keys or not all(isinstance(k,str) and k and isinstance(v,str) and v for k,v in keys.items()):
    raise ValueError('Configure API key to tenant mapping')
app=FastAPI(title='Memory Engine',version='0.1.0')

def scope(namespace: str, authorization: str = Header(default='')):
    if not 1<=len(namespace)<=128: raise HTTPException(422,'Invalid namespace')
    for key,tenant in keys.items():
        if secrets.compare_digest(authorization.encode(),('Bearer '+key).encode()):
            return Scope(tenant=tenant,namespace=namespace)
    raise HTTPException(401,'Invalid API key')

@app.exception_handler(LookupError)
async def not_found(request, exc):
    return JSONResponse(status_code=404,content={'detail':str(exc)})

@app.exception_handler(EmbeddingUnavailable)
async def embedding_unavailable(request, exc):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.get('/health')
def health():
    with service.storage.engine.connect() as c: c.execute(text('SELECT 1'))
    return {'status':'ok'}

@app.post('/v1/{namespace}/memories',status_code=201)
def store(data: MemoryInput,s: Scope=Depends(scope)):
    return service.store(s,data)

@app.post('/v1/{namespace}/memories/{memory_id}/supersede',status_code=201)
def supersede(memory_id: UUID,data: MemoryInput,s: Scope=Depends(scope)):
    return service.store(s,data,memory_id)

@app.post('/v1/{namespace}/search')
def search(data: SearchInput,s: Scope=Depends(scope)):
    return service.search(s,data)

@app.get('/v1/{namespace}/history/{entity}')
def history(entity: str,s: Scope=Depends(scope)):
    return service.storage.history(s,entity)

@app.post('/v1/{namespace}/feedback')
def feedback(data: FeedbackInput,s: Scope=Depends(scope)):
    service.feedback(s,data)
    return {'status':'recorded'}

@app.post('/v1/{namespace}/consolidate/{entity}')
def consolidate(entity: str,s: Scope=Depends(scope)):
    return service.consolidate(s,entity)

@app.post("/v1/{namespace}/review/{entity}")
def review(entity: str, data: RelationInput, s: Scope = Depends(scope)):
    try:
        return service.confirm_relation(s, entity, data)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
