import json
import logging
from time import perf_counter
from opentelemetry import trace
from memory_engine.domain.models import Scope, MemoryInput, SearchInput, FeedbackInput, RelationInput
from memory_engine.ports.storage import Storage, Embeddings, EmbeddingUnavailable
from memory_engine.application.ranking import assemble

log = logging.getLogger(__name__)
tracer = trace.get_tracer('memory_engine')

class MemoryService:
    def __init__(self, storage: Storage, embeddings: Embeddings):
        self.storage, self.embeddings = storage, embeddings
    def store(self, scope: Scope, data: MemoryInput, supersedes=None):
        with tracer.start_as_current_span('memory.store'):
            embedding = None
            if data.index_embedding:
                embedding = self.embeddings.embed(data.content)
                if embedding is None:
                    raise EmbeddingUnavailable("Embedding indexing is unavailable")
            return self.storage.store(scope, data, embedding, self.embeddings.model if embedding else None, supersedes)
    def search(self, scope: Scope, query: SearchInput):
        start=perf_counter()
        with tracer.start_as_current_span('memory.retrieve') as span:
            with tracer.start_as_current_span('memory.candidates'):
                rows=self.storage.candidates(scope, query)
            ranking = {}
            if query.lexical_ranker == "bm25":
                scores = self.storage.bm25_scores(scope, query, [row["id"] for row in rows]) if len(rows) > 1 else {}
                reference = query.query.strip()
                exact_ids = {row["id"] for row in rows if reference in row["sources"]}
                if scores or exact_ids:
                    rows.sort(key=lambda row: (row["id"] in exact_ids, scores.get(row["id"], 0.0)), reverse=True)
                ranking = {"ranking": {"requested": "bm25", "applied": "bm25" if scores else "fts",
                                       "exact_source_priority": bool(exact_ids)}}
            with tracer.start_as_current_span('memory.assembly'):
                items,chars=assemble(rows,query.limit,query.char_budget)
            review = {}
            if query.include_review or query.evidence_mode == "causal":
                review = self._search_review(scope, query, items, chars)
            evidence = evidence_status(query, items, review) if query.evidence_mode else None
            hybrid = {}
            if query.candidate_mode == "hybrid":
                items, chars, status, extra = self._hybrid_candidates(scope, query, rows, items, chars, review)
                hybrid = {"hybrid": {"status": status, "lexical_candidates": len(rows),
                                     "semantic_candidates": extra}}
            if evidence is not None:
                review["evidence"] = evidence
            elapsed=(perf_counter()-start)*1000
            rid=self.storage.record_retrieval(scope,[r['id'] for r in items],elapsed,chars)
            stats={'candidates':len(rows),'selected':len(items),'context_chars':chars,'elapsed_ms':round(elapsed,2)}
            for k,v in stats.items(): span.set_attribute('memory.'+k,v)
            log.info('retrieval',extra={'event_data':{'retrieval_id':str(rid),**stats}})
            return {'retrieval_id':rid,'memories':items,'stats':stats,**review,**hybrid,**ranking}
    def _hybrid_candidates(self, scope, query, rows, items, chars, review):
        model = self.embeddings.model
        if model is None:
            return items, chars, "lexical_fallback_disabled", 0
        try:
            with tracer.start_as_current_span("memory.embedding"):
                embedding = self.embeddings.embed(query.query)
        except EmbeddingUnavailable:
            return items, chars, "lexical_fallback_unavailable", 0
        if embedding is None:
            return items, chars, "lexical_fallback_unavailable", 0

        excluded = {row["id"] for row in rows}
        excluded.update(hint["id"] for hint in review.get("hints", []))
        for link in review.get("confirmed_relations", []):
            excluded.add(link["target_id"])
            if link.get("evidence_memory_id"):
                excluded.add(link["evidence_memory_id"])
        semantic = self.storage.semantic_candidates(scope, query, embedding, model, list(excluded))
        reserved = len(json.dumps(review, default=str, ensure_ascii=False)) if any(review.values()) else 0
        combined, total_chars = assemble([*items, *semantic], query.limit, query.char_budget - reserved)
        return combined, total_chars, "used", len(semantic)

    def _search_review(self, scope, query, items, chars):
        selected = [item["id"] for item in items]
        anchors = [item["id"] for item in items if item.get("lexical", 0) > 0]
        if query.evidence_mode == "causal":
            anchors = [identifier for identifier in anchors if identifier == query.evidence_origin_id]
        anchors = anchors[:3]
        target = query.evidence_target_id if query.evidence_mode == "causal" else None
        links, hints = self.storage.review_context(scope, anchors, selected, query.history, target)
        if query.evidence_mode == "causal":
            links = [
                link for link in links
                if link["target_id"] == query.evidence_target_id
                and link["relation_type"] == "motivated_by"
                and link["confirmation"] == "declared"
                and link["evidence_source"] and link["evidence_quote"].strip()
            ]
            if not links and anchors and target is not None:
                link = self.storage.referenced_cause(scope, anchors[0], target, query.history)
                if link:
                    links = [link]
                    hints = [hint for hint in hints if hint["id"] != link["target_id"]]
        review = {"confirmed_relations": [], "hints": []}
        budget = min(2400, query.char_budget - chars)
        for key, entries in (("confirmed_relations", links), ("hints", hints)):
            for entry in entries:
                proposed = {**review, key: [*review[key], entry]}
                if len(json.dumps(proposed, default=str, ensure_ascii=False)) <= budget:
                    review = proposed
        return review

    def confirm_relation(self, scope: Scope, entity: str, data: RelationInput):
        with tracer.start_as_current_span("memory.confirm_relation"):
            return self.storage.confirm_relation(scope, entity, data)

    def feedback(self,scope: Scope,data: FeedbackInput):
        with tracer.start_as_current_span('memory.feedback'):
            self.storage.feedback(scope,data)
    def consolidate(self,scope: Scope,entity: str):
        with tracer.start_as_current_span('memory.consolidate'):
            return self.storage.consolidate(scope,entity)


def evidence_status(query: SearchInput, items: list[dict], review: dict) -> dict:
    """Describe scoped support in this pack without interpreting the question."""
    mode = query.evidence_mode
    result = {"mode": mode, "status": "abstained", "reason": "no_support_in_context"}
    if query.evidence_origin_id is None or (mode == "causal" and query.evidence_target_id is None):
        return {**result, "reason": "explicit_scope_required"}
    if mode == "causal" and review["confirmed_relations"]:
        return {"mode": mode, "status": "supported", "field": "confirmed_relations", "index": 0}
    if mode == "current":
        for index, item in enumerate(items):
            if (item["id"] == query.evidence_origin_id and item["status"] == "active"
                    and item.get("lexical", 0) > 0 and any(item["sources"])):
                return {"mode": mode, "status": "supported", "field": "memories", "index": index}
    return result