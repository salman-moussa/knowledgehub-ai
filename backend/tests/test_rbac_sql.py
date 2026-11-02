"""Permission-aware retrieval in SQL (Lab 09 step 2a). Real PostgreSQL, fake embeddings, rolled back after each test.

The filter must be inside the query that ranks: forbidden chunks never compete and never leave the database.
"""

import inspect

import pytest

from app.services.retrieval import hybrid, keyword, vector
from app.services.security import rbac

pytestmark = pytest.mark.db

IT_TEXT = "VPN setup: connect to the VPN gateway vpn-gw.meridian.example with your MFA code."
GENERAL_TEXT = "Printer setup: connect to the office printer from the network settings page."
QUESTION = "VPN setup gateway"


@pytest.fixture
def docs(indexed_doc):
    """One IT-Restricted document that matches the question closely and one weaker General document."""
    return {"it": indexed_doc("IT-Restricted", text=IT_TEXT), "general": indexed_doc("General", text=GENERAL_TEXT)}


def test_vector_filter_excludes_forbidden_kb(db, users, kbs, docs) -> None:
    allowed = rbac.allowed_kb_ids(users["employee"], db)
    hits = vector.search(db, QUESTION, allowed_kb_ids=allowed, kb_id=None, top_k=20)

    assert hits, "the General chunk must still be found"
    assert {h.kb_id for h in hits} == {kbs["General"].id}
    assert docs["it"].id not in {h.document_id for h in hits}


def test_keyword_filter_excludes_forbidden_kb(db, users, kbs, docs) -> None:
    allowed = rbac.allowed_kb_ids(users["employee"], db)
    hits = keyword.search(db, QUESTION, allowed_kb_ids=allowed, kb_id=None, top_k=20)

    assert hits, "the General chunk shares the word 'setup'"
    assert {h.kb_id for h in hits} == {kbs["General"].id}
    assert docs["it"].id not in {h.document_id for h in hits}


def test_empty_allowed_returns_nothing(db, kbs, docs) -> None:
    # Fail closed: no readable KB means no hit, even when a kb_id with documents is given.
    general = kbs["General"].id
    assert vector.search(db, QUESTION, allowed_kb_ids=[], kb_id=general, top_k=20) == []
    assert keyword.search(db, QUESTION, allowed_kb_ids=[], kb_id=general, top_k=20) == []
    assert hybrid.search(db, QUESTION, allowed_kb_ids=[], kb_id=general, top_k=20) == []


def test_only_indexed_documents_searchable(db, users, kbs, indexed_doc) -> None:
    ready = indexed_doc("General", text=GENERAL_TEXT)
    for status in ("pending", "processing", "failed", "deleted"):
        indexed_doc("General", text=GENERAL_TEXT, status=status)
    allowed = rbac.allowed_kb_ids(users["admin"], db)

    for search in (vector.search, keyword.search):
        hits = search(db, "printer setup", allowed_kb_ids=allowed, kb_id=None, top_k=20)
        assert {h.document_id for h in hits} == {ready.id}
        assert {h.kb_id for h in hits} == {kbs["General"].id}


def test_kb_id_narrows_inside_allowed(db, users, kbs, docs) -> None:
    every_kb = rbac.allowed_kb_ids(users["admin"], db)
    hits = vector.search(db, QUESTION, allowed_kb_ids=every_kb, kb_id=kbs["General"].id, top_k=20)
    assert hits and {h.kb_id for h in hits} == {kbs["General"].id}

    # The SQL holds even if an endpoint forgot its check: the selected KB is not in the allowed list.
    employee_kbs = rbac.allowed_kb_ids(users["employee"], db)
    assert vector.search(db, QUESTION, allowed_kb_ids=employee_kbs, kb_id=kbs["IT-Restricted"].id, top_k=20) == []


def test_allowed_kb_ids_is_required_keyword_only() -> None:
    # A caller that forgets the permission list must fail with a TypeError, not search every KB.
    for function in (vector.search, keyword.search, hybrid.search, hybrid.retrieve):
        parameter = inspect.signature(function).parameters["allowed_kb_ids"]
        assert parameter.kind is inspect.Parameter.KEYWORD_ONLY, function.__qualname__
        assert parameter.default is inspect.Parameter.empty, f"{function.__module__}.{function.__qualname__}"
