# First Codex task

Read AGENTS.md, README.md and docs/ARCHITECTURE.md. Validate the existing starter; do not redesign it.
1. Copy .env.example to .env if absent; do not overwrite configured secrets.
2. Build Docker Compose and inspect migration/API health. Fix actual startup errors only.
3. Run unit and integration tests. Add a two-tenant isolation test including search, history, supersede and feedback. Use distinct keys and disposable namespaces.
4. Connect the MCP bridge using the local Codex version; verify tools and explicitly invoke the memory skill.
5. Demonstrate login library X -> Y, historical recall, feedback, and idempotent consolidation.
6. Record commands and observed results. Stop after P0 and report blockers, do not implement P1 yet.
