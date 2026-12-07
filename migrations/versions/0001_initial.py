from alembic import op
revision = '0001'
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    op.execute('CREATE EXTENSION IF NOT EXISTS vector')
    op.execute('''CREATE TABLE memories (
      tenant text NOT NULL, namespace text NOT NULL, id uuid NOT NULL,
      entity text NOT NULL, kind text NOT NULL, content text NOT NULL,
      tags text[] NOT NULL DEFAULT '{}', sources text[] NOT NULL DEFAULT '{}',
      status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','superseded')),
      valid_from timestamptz NOT NULL DEFAULT now(), valid_until timestamptz,
      recorded_at timestamptz NOT NULL DEFAULT now(), supersedes uuid,
      embedding vector, embedding_model text,
      PRIMARY KEY (tenant, namespace, id),
      FOREIGN KEY (tenant, namespace, supersedes) REFERENCES memories (tenant, namespace, id)
    )''')
    op.execute('CREATE INDEX memory_scope_entity ON memories(tenant, namespace, entity, status)')
    op.execute('CREATE INDEX memory_tags ON memories USING gin(tags)')
    op.execute("CREATE INDEX memory_fts ON memories USING gin(to_tsvector('simple',content))")
    op.execute('''CREATE TABLE retrievals (
      tenant text NOT NULL, namespace text NOT NULL, id uuid NOT NULL,
      memory_ids uuid[] NOT NULL, elapsed_ms double precision NOT NULL,
      context_chars integer NOT NULL, created_at timestamptz DEFAULT now(),
      PRIMARY KEY(tenant, namespace,id))''')
    op.execute('''CREATE TABLE feedback (
      tenant text NOT NULL, namespace text NOT NULL, retrieval_id uuid NOT NULL,
      memory_id uuid NOT NULL, rating text NOT NULL CHECK(rating IN ('helpful','irrelevant','outdated')),
      created_at timestamptz DEFAULT now(),
      PRIMARY KEY(tenant,namespace,retrieval_id,memory_id),
      FOREIGN KEY(tenant,namespace,retrieval_id) REFERENCES retrievals(tenant,namespace,id),
      FOREIGN KEY(tenant,namespace,memory_id) REFERENCES memories(tenant,namespace,id))''')
    op.execute('''CREATE TABLE consolidations (
      tenant text NOT NULL, namespace text NOT NULL, entity text NOT NULL,
      version integer NOT NULL, fingerprint text NOT NULL, summary text NOT NULL,
      source_ids uuid[] NOT NULL, created_at timestamptz DEFAULT now(),
      PRIMARY KEY(tenant,namespace,entity,version))''')

def downgrade():
    for table in ('consolidations','feedback','retrievals','memories'):
        op.execute(f'DROP TABLE {table}')
