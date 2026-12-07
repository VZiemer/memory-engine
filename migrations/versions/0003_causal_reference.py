"""Exact sources for a declared causal evidence reference."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE memories ADD COLUMN causal_reference text
        CHECK (causal_reference IS NULL OR (
            kind = 'decision' AND char_length(btrim(causal_reference)) BETWEEN 1 AND 512
        ))
    """)
    op.execute("CREATE INDEX memories_sources_gin ON memories USING gin (sources)")


def downgrade():
    op.execute("DROP INDEX memories_sources_gin")
    op.execute("ALTER TABLE memories DROP COLUMN causal_reference")
