from typing import Literal
from pydantic import BaseModel, Field, model_validator
from uuid import UUID

class Scope(BaseModel):
    tenant: str
    namespace: str = Field(min_length=1,max_length=128)

class MemoryInput(BaseModel):
    entity: str = Field(min_length=1,max_length=128)
    kind: Literal['fact','decision','incident','constraint','lesson','procedure'] = 'fact'
    content: str = Field(min_length=1,max_length=16000)
    tags: list[str] = Field(default_factory=list,max_length=40)
    sources: list[str] = Field(default_factory=list,max_length=40)

    index_embedding: bool = False
    causal_reference: str | None = Field(default=None, min_length=1, max_length=512)

    @model_validator(mode="after")
    def validate_causal_reference(self):
        if self.causal_reference is not None and (
            self.kind != "decision" or not self.causal_reference.strip()
            or self.causal_reference.strip() != self.causal_reference
        ):
            raise ValueError("Provide an exact non-blank causal reference on a decision")
        return self


class SearchInput(BaseModel):
    query: str = Field(min_length=1,max_length=4000)
    entity: str | None = None
    tags: list[str] = Field(default_factory=list,max_length=40)
    history: bool = False
    include_review: bool = False
    candidate_mode: Literal["lexical", "hybrid"] = "lexical"
    lexical_ranker: Literal["fts", "bm25"] = "fts"
    evidence_mode: Literal["causal", "current"] | None = None
    evidence_origin_id: UUID | None = None
    evidence_target_id: UUID | None = None
    limit: int = Field(default=8,ge=1,le=50)
    char_budget: int = Field(default=6000,ge=256,le=40000)

class FeedbackInput(BaseModel):
    retrieval_id: UUID
    memory_id: UUID
    rating: Literal['helpful','irrelevant','outdated']

class RelationInput(BaseModel):
    origin_id: UUID
    target_id: UUID
    relation_type: Literal["motivated_by"] = "motivated_by"
    evidence_source: str = Field(min_length=1, max_length=512)
    evidence_quote: str = Field(min_length=8, max_length=1000)
