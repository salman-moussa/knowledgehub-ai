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
    # 1. CREATE EXTENSION IF NOT EXISTS vector
    # 2. chunks.embedding vector(EMBEDDING_DIM), nullable
    # 3. chunks.tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED
    # 4. chunks_embedding_hnsw_idx: USING hnsw (embedding vector_cosine_ops)
    #    WITH (m = 16, ef_construction = 64)
    # 5. chunks_tsv_gin_idx: USING gin (tsv)
    raise NotImplementedError  # TODO(lab-04): one op.execute(...) per statement


def downgrade() -> None:
    # Drop 5, 4, 3, 2 in that order. Keep the extension.
    raise NotImplementedError  # TODO(lab-04)
