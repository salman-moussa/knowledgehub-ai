import pytest

from app.services.retrieval import vector
from app.services.security import rbac

pytestmark = pytest.mark.db


def test_employee_vector_search_never_returns_it_chunks(db, users, kbs, indexed_doc):
    # An IT chunk that is almost identical to the query, and a weaker General chunk.
    it_doc = indexed_doc("IT-Restricted", text="VPN setup: connect to vpn-gw.meridian.example with MFA.")
    indexed_doc("General", text="Remote work policy: staff may work from home two days a week.")

    allowed = rbac.allowed_kb_ids(users["employee"], db)
    hits = vector.search(db, "How do I set up the VPN?", allowed_kb_ids=allowed,
                         kb_id=None, top_k=20)

    it_kb = kbs["IT-Restricted"].id
    for hit in hits:
        message = f"IT-Restricted chunk returned to employee: chunk_id={hit.chunk_id}, kb_id={hit.kb_id}"
        assert hit.kb_id != it_kb, message
    assert it_doc.id not in {hit.document_id for hit in hits}
    assert hits, "the General chunk must be returned, so the test cannot pass by returning nothing"
