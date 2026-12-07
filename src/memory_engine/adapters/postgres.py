import hashlib
import json
from uuid import uuid4, UUID
from sqlalchemy import create_engine, text
from memory_engine.domain.models import Scope, MemoryInput, SearchInput, FeedbackInput

class PostgresStorage:
    def __init__(self,url: str):
        self.engine = create_engine(url,pool_pre_ping=True)
    @staticmethod
    def params(scope: Scope):
        return {'tenant':scope.tenant,'namespace':scope.namespace}
    def store(self,scope: Scope,data: MemoryInput,embedding,model,supersedes=None):
        p = {**self.params(scope),**data.model_dump(),'id':uuid4(),'embedding':json.dumps(embedding) if embedding is not None else None,'model':model,'old':supersedes}
        with self.engine.begin() as c:
            if supersedes:
                old = c.execute(text("UPDATE memories SET status='superseded',valid_until=now() WHERE tenant=:tenant AND namespace=:namespace AND id=:old AND entity=:entity AND status='active' RETURNING id"),p).first()
                if not old: raise LookupError('Active predecessor not found in scope/entity')
            row = c.execute(text('''INSERT INTO memories(tenant,namespace,id,entity,kind,content,tags,sources,embedding,embedding_model,supersedes,causal_reference)
                VALUES(:tenant,:namespace,:id,:entity,:kind,:content,:tags,:sources,CAST(:embedding AS vector),:model,:old,:causal_reference)
                RETURNING id,entity,kind,content,tags,sources,status,valid_from,valid_until,recorded_at,supersedes'''),p).mappings().one()
            record = dict(row)
            if data.causal_reference is not None:
                record["causal_reference"] = data.causal_reference
            return record
    def candidates(self,scope: Scope,query: SearchInput):
        p={**self.params(scope),**query.model_dump()}
        sql='''WITH query_terms AS (
            SELECT plainto_tsquery('simple', :query) AS exact_query,
                   tsvector_to_array(to_tsvector('portuguese', :query)) AS terms
          ), scored AS (
          SELECT m.id,m.entity,m.kind,m.content,m.tags,m.sources,m.status,m.valid_from,m.valid_until,m.recorded_at,m.supersedes,
          CASE
            WHEN ts_rank_cd(to_tsvector('simple',m.content), q.exact_query)>0
              THEN 1 + ts_rank_cd(to_tsvector('simple',m.content), q.exact_query)
            WHEN overlap.matches >= CASE WHEN cardinality(q.terms)=1 THEN 1
                                         ELSE greatest(2, ceil(cardinality(q.terms)*0.4)) END
              THEN overlap.matches::double precision / cardinality(q.terms)
            ELSE 0
          END AS lexical,
          0 AS semantic,
          CASE WHEN m.tags && CAST(:tags AS text[]) THEN 1 ELSE 0 END AS tag_match,
          COALESCE((SELECT greatest(-0.2,least(0.2,0.03*COALESCE(sum(CASE f.rating WHEN 'helpful' THEN 1 WHEN 'irrelevant' THEN -1 ELSE 0 END),0))) FROM feedback f WHERE f.tenant=m.tenant AND f.namespace=m.namespace AND f.memory_id=m.id),0) AS feedback_boost
          FROM memories m CROSS JOIN query_terms q
          CROSS JOIN LATERAL (
            SELECT count(*) AS matches FROM unnest(q.terms) AS term
            WHERE term = ANY(tsvector_to_array(to_tsvector('portuguese', m.content)))
          ) overlap WHERE m.tenant=:tenant AND m.namespace=:namespace AND (:history OR m.status='active') AND (CAST(:entity AS text) IS NULL OR m.entity=:entity))
          SELECT *, lexical+semantic+tag_match+feedback_boost AS score FROM scored
          WHERE lexical>0 OR tag_match>0 OR CAST(:entity AS text) IS NOT NULL ORDER BY score DESC,recorded_at DESC,id LIMIT 200'''
        with self.engine.connect() as c:
            return [dict(r) for r in c.execute(text(sql),p).mappings()]
    def semantic_candidates(self, scope, query, embedding, model, excluded):
        params = {**self.params(scope), "history": query.history, "entity": query.entity,
                  "embedding": json.dumps(embedding), "model": model, "excluded": excluded}
        sql = """
            WITH matches AS (
                SELECT id,entity,kind,content,tags,sources,status,valid_from,valid_until,recorded_at,supersedes,
                       CASE WHEN vector_dims(embedding)=vector_dims(CAST(:embedding AS vector))
                                      AND vector_norm(embedding)>0
                            THEN 1 - (embedding <=> CAST(:embedding AS vector))
                       END AS semantic
                FROM memories
                WHERE tenant=:tenant AND namespace=:namespace
                  AND (:history OR status='active')
                  AND (CAST(:entity AS text) IS NULL OR entity=:entity)
                  AND embedding_model=:model AND embedding IS NOT NULL
                  AND NOT (id=ANY(CAST(:excluded AS uuid[])))
            )
            SELECT *, 0 AS lexical, 0 AS tag_match, 0 AS feedback_boost, semantic AS score
            FROM matches WHERE semantic BETWEEN 0.65 AND 1.000001
            ORDER BY semantic DESC, recorded_at DESC, id LIMIT 10
        """
        with self.engine.connect() as conn:
            return [dict(row, candidate_origin="semantic_only") for row in conn.execute(text(sql), params).mappings()]

    def history(self,scope: Scope,entity: str):
        with self.engine.connect() as c:
            return [dict(r) for r in c.execute(text('SELECT id,entity,kind,content,tags,sources,status,valid_from,valid_until,recorded_at,supersedes FROM memories WHERE tenant=:tenant AND namespace=:namespace AND entity=:entity ORDER BY valid_from,id'),{**self.params(scope),'entity':entity}).mappings()]
    def record_retrieval(self,scope,ids,elapsed_ms,chars):
        rid=uuid4()
        with self.engine.begin() as c:
            c.execute(text('INSERT INTO retrievals(tenant,namespace,id,memory_ids,elapsed_ms,context_chars) VALUES(:tenant,:namespace,:id,:ids,:elapsed,:chars)'),{**self.params(scope),'id':rid,'ids':ids,'elapsed':elapsed_ms,'chars':chars})
        return rid
    def feedback(self,scope,data: FeedbackInput):
        p={**self.params(scope),**data.model_dump()}
        with self.engine.begin() as c:
            result=c.execute(text('''INSERT INTO feedback(tenant,namespace,retrieval_id,memory_id,rating)
            SELECT :tenant,:namespace,:retrieval_id,:memory_id,:rating FROM retrievals WHERE tenant=:tenant AND namespace=:namespace AND id=:retrieval_id AND :memory_id=ANY(memory_ids)
            ON CONFLICT(tenant,namespace,retrieval_id,memory_id) DO UPDATE SET rating=excluded.rating,created_at=now()'''),p)
            if not result.rowcount: raise LookupError('Memory was not retrieved in this scope')
    def consolidate(self,scope,entity):
        p={**self.params(scope),'entity':entity}
        with self.engine.begin() as c:
            # Serialize consolidation per entity; originals remain untouched.
            c.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key,0))'),{'key':json.dumps([scope.tenant,scope.namespace,entity])})
            rows=list(c.execute(text('SELECT id,kind,content,status FROM memories WHERE tenant=:tenant AND namespace=:namespace AND entity=:entity ORDER BY valid_from,id'),p).mappings())
            fingerprint=hashlib.sha256(json.dumps([dict(r) for r in rows],default=str).encode()).hexdigest()
            latest=c.execute(text('SELECT version,fingerprint,summary,source_ids FROM consolidations WHERE tenant=:tenant AND namespace=:namespace AND entity=:entity ORDER BY version DESC LIMIT 1'),p).mappings().first()
            if latest and latest['fingerprint']==fingerprint: return {**dict(latest),'changed':False}
            # Deterministic baseline, not LLM inference. Include source IDs.
            summary='\n'.join(f"[{r['status']}] {r['kind']}: {r['content']}" for r in rows)
            version=1 if not latest else latest['version']+1
            ids=[r['id'] for r in rows]
            c.execute(text('INSERT INTO consolidations(tenant,namespace,entity,version,fingerprint,summary,source_ids) VALUES(:tenant,:namespace,:entity,:version,:fingerprint,:summary,:ids)'),{**p,'version':version,'fingerprint':fingerprint,'summary':summary,'ids':ids})
            return {'version':version,'fingerprint':fingerprint,'summary':summary,'source_ids':ids,'changed':True}
    def entities(self):
        with self.engine.connect() as c:
            return [(Scope(tenant=r.tenant,namespace=r.namespace),r.entity) for r in c.execute(text('SELECT DISTINCT tenant,namespace,entity FROM memories'))]

    def confirm_relation(self, scope, entity, data):
        params = {**self.params(scope), **data.model_dump(), "entity": entity}
        with self.engine.begin() as conn:
            rows = conn.execute(text("""
                SELECT id,entity,kind,content,sources FROM memories
                WHERE tenant=:tenant AND namespace=:namespace AND id IN (:origin_id,:target_id)
            """), params).mappings()
            records = {row["id"]: row for row in rows}
            origin = records.get(data.origin_id)
            target = records.get(data.target_id)
            if origin is None or target is None or origin["entity"] != entity:
                raise LookupError("Relation endpoints not found in this scope/entity")
            if origin["kind"] != "decision" or target["kind"] != "incident":
                raise ValueError("motivated_by requires a decision and an incident")
            if (data.evidence_source not in origin["sources"] or
                    not data.evidence_quote.strip() or data.evidence_quote not in origin["content"]):
                raise ValueError("Provide a registered origin source and an exact origin quote")

            inserted = conn.execute(text("""
                INSERT INTO memory_relations
                    (tenant,namespace,origin_id,target_id,relation_type,evidence_source,evidence_quote)
                VALUES (:tenant,:namespace,:origin_id,:target_id,:relation_type,:evidence_source,:evidence_quote)
                ON CONFLICT DO NOTHING RETURNING confirmed_at
            """), params).first()
            record = conn.execute(text("""
                SELECT origin_id,target_id,relation_type,evidence_source,evidence_quote,confirmed_at
                FROM memory_relations WHERE tenant=:tenant AND namespace=:namespace
                  AND origin_id=:origin_id AND target_id=:target_id AND relation_type=:relation_type
            """), params).mappings().one()
            if (record["evidence_quote"], record["evidence_source"]) != (data.evidence_quote, data.evidence_source):
                raise ValueError("Relation already confirmed with different evidence")
            return {**dict(record), "confirmation": "declared", "changed": inserted is not None}

    def review_context(self, scope, anchors, selected, history, target_id=None):
        if not anchors:
            return [], []
        params = {**self.params(scope), "anchors": anchors, "selected": selected, "history": history,
                  "target_id": target_id}
        with self.engine.connect() as conn:
            # One consistent read for hints and links while memories may be superseded.
            conn = conn.execution_options(isolation_level="REPEATABLE READ")
            links = conn.execute(text("""
                SELECT r.origin_id,r.target_id,r.relation_type,r.evidence_source,r.evidence_quote,
                       r.confirmed_at,o.status AS origin_status,t.status AS target_status,
                       t.entity AS target_entity,t.content AS target_content,t.sources AS target_sources
                FROM memory_relations r
                JOIN memories o ON (o.tenant,o.namespace,o.id)=(r.tenant,r.namespace,r.origin_id)
                JOIN memories t ON (t.tenant,t.namespace,t.id)=(r.tenant,r.namespace,r.target_id)
                WHERE r.tenant=:tenant AND r.namespace=:namespace
                  AND r.origin_id=ANY(CAST(:anchors AS uuid[]))
                  AND (CAST(:target_id AS uuid) IS NULL OR r.target_id=CAST(:target_id AS uuid))
                  AND (:history OR (o.status='active' AND t.status='active'))
                ORDER BY array_position(CAST(:anchors AS uuid[]),r.origin_id),r.confirmed_at,r.target_id
                LIMIT 3
            """), params).mappings().all()
            hints = conn.execute(text("""
                SELECT h.id,h.entity,h.content,h.sources,h.status,a.id AS anchor_id,
                       ARRAY(SELECT DISTINCT tag FROM unnest(h.tags) AS tag
                             WHERE tag=ANY(a.tags) ORDER BY tag) AS shared_tags
                FROM memories a
                JOIN memories h ON (h.tenant,h.namespace,h.entity)=(a.tenant,a.namespace,a.entity)
                WHERE a.tenant=:tenant AND a.namespace=:namespace
                  AND a.id=ANY(CAST(:anchors AS uuid[]))
                  AND (:history OR (a.status='active' AND h.status='active'))
                  AND h.kind='incident' AND h.tags && a.tags
                  AND NOT (h.id=ANY(CAST(:selected AS uuid[])))
                  AND NOT EXISTS (
                      SELECT 1 FROM memory_relations r
                      WHERE (r.tenant,r.namespace,r.target_id)=(h.tenant,h.namespace,h.id)
                        AND r.origin_id=ANY(CAST(:anchors AS uuid[]))

                  )
                ORDER BY array_position(CAST(:anchors AS uuid[]),a.id),h.recorded_at DESC,h.id
                LIMIT 1
            """), params).mappings().all()
        return (
            [{**dict(row), "confirmation": "declared"} for row in links],
            [{**dict(row), "reason": "same_entity_and_shared_tags", "status_of_suggestion": "unconfirmed"}
             for row in hints],
        )

    def referenced_cause(self, scope, origin_id, target_id, history):
        """Resolve one explicitly declared reference and require a unique source record."""
        params = {**self.params(scope), "origin_id": origin_id, "target_id": target_id,
                  "history": history}
        with self.engine.connect() as conn:
            row = conn.execute(text("""
                WITH anchor AS (
                    SELECT id, tenant, namespace, entity, status, sources, causal_reference
                    FROM memories
                    WHERE tenant=:tenant AND namespace=:namespace AND id=:origin_id
                      AND causal_reference IS NOT NULL AND kind='decision'
                      AND (:history OR status='active')
                ), matches AS (
                    SELECT n.id,n.kind,n.entity,n.status,n.content
                    FROM anchor a
                    JOIN memories n ON (n.tenant,n.namespace)=(a.tenant,a.namespace)
                    WHERE n.sources @> ARRAY[a.causal_reference]
                    LIMIT 2
                )
                SELECT a.id AS origin_id, a.status AS origin_status, a.sources AS origin_sources,
                       n.id AS evidence_memory_id, n.status AS evidence_memory_status,
                       a.causal_reference AS reference, r.target_id, r.relation_type,
                       r.evidence_source, r.evidence_quote, r.confirmed_at,
                       t.status AS target_status, t.entity AS target_entity,
                       t.content AS target_content, t.sources AS target_sources
                FROM anchor a CROSS JOIN matches n
                JOIN memory_relations r ON r.origin_id=n.id
                JOIN memories t ON (t.tenant,t.namespace,t.id)=(r.tenant,r.namespace,r.target_id)
                WHERE (r.tenant,r.namespace)=(a.tenant,a.namespace)
                  AND (SELECT count(*) FROM matches)=1
                  AND n.id<>a.id AND n.kind='decision' AND n.entity=a.entity
                  AND r.target_id=:target_id AND r.relation_type='motivated_by'
                  AND r.evidence_source=a.causal_reference
                  AND position(r.evidence_quote IN n.content)>0
                  AND length(btrim(r.evidence_quote))>0
                  AND (:history OR (n.status='active' AND t.status='active'))
            """), params).mappings().one_or_none()
        return {**dict(row), "confirmation": "declared", "provenance": "exact_reference"} if row else None

    def bm25_scores(self, scope: Scope, query: SearchInput, ids: list[UUID]) -> dict[UUID, float]:
        """Okapi BM25 on the fixed FTS pool, using filtered corpus statistics."""
        params = {**self.params(scope), "query": query.query, "history": query.history,
                  "entity": query.entity, "ids": ids}
        sql = """
            WITH scope_docs AS MATERIALIZED (
                SELECT id, content FROM memories
                WHERE tenant=:tenant AND namespace=:namespace
                  AND (:history OR status='active')
                  AND (CAST(:entity AS text) IS NULL OR entity=:entity)
                LIMIT 5001
            ), query_terms AS (
                SELECT unnest(tsvector_to_array(to_tsvector('simple', :query))) AS term
            ), vectors AS MATERIALIZED (
                SELECT id, to_tsvector('simple', content) AS vec FROM scope_docs
                WHERE (SELECT count(*) FROM scope_docs) <= 5000
            ), tokens AS MATERIALIZED (
                SELECT v.id, term.lexeme, cardinality(term.positions) AS tf
                FROM vectors v CROSS JOIN LATERAL unnest(v.vec) AS term
            ), lengths AS (
                SELECT v.id, COALESCE(sum(t.tf), 0) AS dl
                FROM vectors v LEFT JOIN tokens t ON t.id=v.id GROUP BY v.id
            ), corpus AS (
                SELECT count(*) AS n, avg(dl)::double precision AS avgdl FROM lengths
            ), matched AS MATERIALIZED (
                SELECT t.id, t.lexeme, t.tf FROM tokens t JOIN query_terms q ON q.term=t.lexeme
            ), df AS (
                SELECT lexeme, count(*) AS count FROM matched GROUP BY lexeme
            )
            SELECT m.id, sum(
                ln(1.0 + (c.n - df.count + 0.5) / (df.count + 0.5))
                * (m.tf * 2.2) / (m.tf + 1.2 * (0.25 + 0.75 * l.dl / nullif(c.avgdl, 0)))
            ) AS bm25
            FROM matched m
            JOIN df ON df.lexeme=m.lexeme JOIN lengths l ON l.id=m.id CROSS JOIN corpus c
            WHERE m.id=ANY(CAST(:ids AS uuid[]))
            GROUP BY m.id
        """
        with self.engine.connect() as conn:
            return {row.id: float(row.bm25) for row in conn.execute(text(sql), params)}
