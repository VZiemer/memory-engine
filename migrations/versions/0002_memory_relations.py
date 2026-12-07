"""Explicit, scope-bound memory relations."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE memory_relations (
            tenant text NOT NULL,
            namespace text NOT NULL,
            origin_id uuid NOT NULL,
            target_id uuid NOT NULL,
            relation_type text NOT NULL CHECK (relation_type = 'motivated_by'),
            evidence_source text NOT NULL,
            evidence_quote text NOT NULL,
            confirmed_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant, namespace, origin_id, target_id, relation_type),
            CHECK (origin_id <> target_id),
            FOREIGN KEY (tenant, namespace, origin_id) REFERENCES memories (tenant, namespace, id),
            FOREIGN KEY (tenant, namespace, target_id) REFERENCES memories (tenant, namespace, id)
        )
    """)


def downgrade():
    op.execute("DROP TABLE memory_relations")
