import json
from typing import Any

def public_memory(row: dict[str,Any]) -> dict[str,Any]:
    return {k:v for k,v in row.items() if k not in {'embedding','embedding_model','tenant','namespace'}}

def assemble(rows: list[dict], limit: int, budget: int) -> tuple[list[dict],int]:
    # Budget covers serialized memory list, not whole prompt or tokens.
    result: list[dict] = []
    for row in rows:
        item = public_memory(row)
        candidate = [*result,item]
        if len(json.dumps(candidate,default=str,ensure_ascii=False)) <= budget:
            result.append(item)
        if len(result) >= limit:
            break
    return result,len(json.dumps(result,default=str,ensure_ascii=False))
