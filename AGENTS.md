# Instructions for coding agents
- MVP first: preserve the existing architecture; implement one vertical slice at a time.
- Python 3.12, FastAPI, PostgreSQL/pgvector, Alembic, MCP stdio bridge, Docker Compose.
- Domain must not import infrastructure. Use explicit ports and keep tenant scoping in every query.
- Preserve originals and provenance on supersession. Derived snapshots are rebuildable. Never treat feedback as truth.
- Never commit credentials or log memory content by default. Do not expose the dev API publicly.
- Before declaring a feature done, run relevant tests and record exact commands/results. Do not claim Compose was tested if it was not.
- See docs/ROADMAP.md; do not implement later phases unless explicitly requested.
