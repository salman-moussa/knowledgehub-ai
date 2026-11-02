"""Background ingestion of an uploaded document (Session 9, Lab 09 step 5, Prompt F.1).

The upload endpoint queues ingest_document_job(doc.id) with FastAPI BackgroundTasks after it has committed the
`pending` row. The job runs after the response, in the same process, so it must open its own database session.
"""

import logging
from uuid import UUID

from app.config import get_settings
from app.db import SessionLocal
from app.services.embeddings import embed_texts
from app.services.ingestion import pipeline
from app.services.retrieval import vector

logger = logging.getLogger(__name__)


def ingest_document_job(document_id: UUID) -> None:
    # TODO(lab-09): Prompt F.1 item 5. Own session (SessionLocal), claim pending -> processing with a conditional
    # update, build_chunks -> embed_texts -> replace the chunks (vector.store_chunks) -> indexed, one commit.
    # Every error path ends in failed; unknown errors store "internal_error: see server logs".
    raise NotImplementedError
