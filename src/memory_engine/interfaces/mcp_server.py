"""Local stdio bridge; never exposes a public unauthenticated MCP endpoint."""
import os
from typing import Literal
from urllib.parse import quote
import httpx
from mcp.server.fastmcp import FastMCP

mcp=FastMCP('memory-engine')
base=os.getenv('MEMORY_API_URL','http://127.0.0.1:8000').rstrip('/')
namespace=os.environ['MEMORY_NAMESPACE']
headers={'Authorization':'Bearer '+os.environ['MEMORY_API_KEY']}

def call(method,path,data=None):
    r=httpx.request(method,f'{base}/v1/{quote(namespace,safe="")}/{path}',headers=headers,json=data,timeout=90)
    r.raise_for_status()
    return r.json()

@mcp.tool()
def memory_store(entity: str, content: str, kind: str='fact', tags: list[str]|None=None, sources: list[str]|None=None, causal_reference: str | None=None, index_embedding: bool=False) -> dict:
    """Store verified facts or approved decisions with evidence references. Do not store secrets."""
    return call('POST','memories',dict(entity=entity,content=content,kind=kind,tags=tags or [],sources=sources or [],causal_reference=causal_reference,index_embedding=index_embedding))

@mcp.tool()
def context_build(query: str, entity: str|None=None, tags: list[str]|None=None, history: bool=False, char_budget: int=6000, limit: int=8, include_review: bool=False,
                  evidence_mode: Literal["causal", "current"] | None = None,
                  evidence_origin_id: str | None = None, evidence_target_id: str | None = None,
                  candidate_mode: Literal["lexical", "hybrid"] = "lexical",
                  lexical_ranker: Literal["fts", "bm25"] = "fts") -> dict:
    """Retrieve ranked candidates, optional hints, and scoped evidence status.
    For causal evidence supply both memory IDs. For current evidence supply the record ID.
    Hints and candidates alone are not causal evidence. Abstain when evidence status is abstained.
    Hybrid adds semantic candidates only. Historical memories are not current instructions.
    """
    return call('POST','search',dict(query=query,entity=entity,tags=tags or [],history=history,char_budget=char_budget,limit=limit,include_review=include_review,
                evidence_mode=evidence_mode,evidence_origin_id=evidence_origin_id,evidence_target_id=evidence_target_id,candidate_mode=candidate_mode,lexical_ranker=lexical_ranker))

@mcp.tool()
def memory_history(entity: str) -> list:
    """Read the chronological record for a specific entity, including superseded memories."""
    return call('GET','history/'+quote(entity,safe=''))

@mcp.tool()
def memory_supersede(memory_id: str, entity: str, content: str, kind: str='decision', tags: list[str]|None=None, sources: list[str]|None=None, causal_reference: str | None=None, index_embedding: bool=False) -> dict:
    """Replace an approved active memory while retaining its history."""
    return call('POST','memories/'+quote(memory_id,safe='')+'/supersede',dict(entity=entity,content=content,kind=kind,tags=tags or [],sources=sources or [],causal_reference=causal_reference,index_embedding=index_embedding))

@mcp.tool()
def memory_feedback(retrieval_id: str,memory_id: str,rating: str) -> dict:
    """Record helpful, irrelevant or outdated feedback for a retrieved memory."""
    return call('POST','feedback',dict(retrieval_id=retrieval_id,memory_id=memory_id,rating=rating))

@mcp.tool()
def memory_consolidate(entity: str) -> dict:
    """Create a deterministic versioned snapshot of an entity's memory history."""
    return call('POST','consolidate/'+quote(entity,safe=''))

@mcp.tool()
def memory_confirm_relation(entity: str, origin_id: str, target_id: str,
                            evidence_source: str, evidence_quote: str) -> dict:
    """Record a caller-confirmed causal link using an exact quote from the decision. Never infer one."""
    return call("POST", "review/" + quote(entity, safe=""), {
        "origin_id": origin_id, "target_id": target_id, "relation_type": "motivated_by",
        "evidence_source": evidence_source, "evidence_quote": evidence_quote,
    })


if __name__=='__main__':  mcp.run(transport='stdio')
