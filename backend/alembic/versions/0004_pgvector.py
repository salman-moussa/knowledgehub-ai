"""pgvector embeddings, HNSW and full-text index on chunks.

Revision ID: 0004_pgvector
Revises: 0003_documents_chunks
"""

from alembic import op

revision = "0004_pgvector"
down_revision = "0003_documents_chunks"
branch_labels = None
depends_on = None

EMBEDDING_DIM = 768  # must equal EMBEDDING_DIM in .env; changing it = new migration + full re-embed


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(f"ALTER TABLE chunks ADD COLUMN embedding vector({EMBEDDING_DIM})")
    op.execute(
        "ALTER TABLE chunks ADD COLUMN tsv tsvector "
        "GENERATED ALWAYS AS (to_tsvector('english', content)) STORED"
    )
    op.execute(
        "CREATE INDEX chunks_embedding_hnsw_idx ON chunks "
        "USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)"
    )
    op.execute("CREATE INDEX chunks_tsv_gin_idx ON chunks USING gin (tsv)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS chunks_tsv_gin_idx")
    op.execute("DROP INDEX IF EXISTS chunks_embedding_hnsw_idx")
    op.execute("ALTER TABLE chunks DROP COLUMN IF EXISTS tsv")
    op.execute("ALTER TABLE chunks DROP COLUMN IF EXISTS embedding")
