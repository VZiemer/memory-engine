# Weekend MVP roadmap

## P0 — validate the starter
- [ ] Build Compose and run migrations from a clean volume.
- [ ] Run the integration test and prove isolation with two distinct tenant API keys.
- [ ] Register, retrieve, supersede, retrieve history, submit feedback and consolidate through Codex MCP.
- [ ] Validate Ollama embeddings and compare lexical versus hybrid retrieval.
- [ ] Capture trace in the optional collector and inspect scores and character budget.
- [ ] Tag v0.1 only after the demo succeeds.

## P1 — intelligence, not more infrastructure
- [ ] Add typed relationships (motivated_by, contradicts, affects, derived_from), provenance and bounded graph traversal.
- [ ] Add exact token budgeting per model; current budget is serialized characters only.
- [ ] Add dirty entity queue instead of periodically scanning all entities; durable retry and concurrency controls.
- [ ] Add evidence-backed LLM consolidation with validation and versioned summaries; retrieve fresh summaries and expand sources on demand.
- [ ] Extend feedback with test outcomes and bounded ranking evaluation. Outdated feedback must trigger review, not automatic invalidation.
- [ ] Add bitemporal query semantics and explicit disputed/invalidated states.
- [ ] Add RLS with a non-owner app role, namespace-level grants, API key rotation and deletion/retention policy before shared deployment.
- [ ] Add Bedrock embedding/inference adapters and environment-specific deployment (ECS/RDS, TLS, secrets).

## P2 — benchmark and dogfood
- [ ] Freeze task set with known decisions, regressions and stale memories; compare baseline, lexical, hybrid and competing memory implementation.
- [ ] Measure correctness, provenance, token usage (including indexing), elapsed time and cost.
- [ ] Use in Scheduler and EaaS; publish reproducible results.

Outside scope: avatar, agent runtime, graph database, web dashboard, procedural autonomous learning, PQC.
