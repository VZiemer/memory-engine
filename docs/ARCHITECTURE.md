# Architecture

Same Python image for API and optional worker. REST is the service boundary; stdio MCP translates tool calls to authenticated REST. Coding agents are native to Codex, with project-scoped memory access. Local Compose uses PostgreSQL and optional Ollama/OTel. A future AWS deployment can reuse the image and replace configured endpoints/adapters; it is not provisioned here.

```mermaid
flowchart TD
  A[Codex skills] --> B[MCP stdio bridge]
  B --> C[REST API]
  R[RIN or EaaS] --> C
  C --> D[Application service]
  W[Optional worker] --> D
  D --> P[Storage port]
  D --> E[Embedding port]
  P --> DB[PostgreSQL pgvector]
  E --> O[Ollama or disabled]
  D --> T[OpenTelemetry and JSON logs]
```

Tenant is derived from bearer API key; namespace is selected by caller within that tenant. Every database query for public operations is scoped. The worker is trusted across tenants. No RLS or namespace ACL yet: private local use only. All namespace access within a tenant is permitted. PostgreSQL owner credentials are used in this development setup.

Original memories retain content on supersession, with effective interval and predecessor reference. Current snapshot consolidation is deterministic and versioned, not semantic summarization; it does not yet feed search. Feedback is recorded and helpful/irrelevant signals modestly boost/demote ranking. Outdated signal is retained for future review. Ranking combines lexical, optional cosine similarity, tags and bounded feedback; the implementation is experimental and currently scans scoped candidate rows rather than using an ANN index. All timestamps are server-generated; full bitemporal queries are deferred.
