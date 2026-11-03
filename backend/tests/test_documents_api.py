"""Document lifecycle endpoints (Lab 09 step 5, Prompt F.1): upload, list, delete and reindex.

Real test database with the seed accounts. The background job runs inside the test transaction (fixture
background_db), embeds with the fake embedder and stores files in a temporary folder (fixture upload_dir).
TestClient runs background tasks before it returns the response, so the job has finished when a call returns.
"""

from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.models import Chunk, Document
from tests.conftest import as_user

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("upload_dir", "background_db")]

CORPUS = Path(__file__).resolve().parents[2] / "data" / "corpus" / "meridian"
NOTE = b"Dock 4 closes at 18:00 on Fridays.\n\nForklift keys are kept in the shift office."
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def upload(client, user, kb, filename: str = "dock_note.txt", data: bytes = NOTE):
    return client.post(f"/api/kbs/{kb.id}/documents", files={"file": (filename, data, "text/plain")},
                       headers=as_user(user))


def chunk_ids(db, document_id) -> set[int]:
    return set(db.scalars(select(Chunk.id).where(Chunk.document_id == document_id)))


def stored(db, document_id) -> Document:
    db.expire_all()  # the job wrote with its own session
    return db.get_one(Document, document_id)


def test_upload_returns_202_pending(client, db, users, kbs) -> None:
    response = upload(client, users["editor"], kbs["Operations"])

    assert response.status_code == 202
    body = response.json()
    assert {key: body[key] for key in ("kb_id", "filename", "mime_type", "version", "status", "error",
                                       "page_count", "indexed_at")} == {
        "kb_id": str(kbs["Operations"].id), "filename": "dock_note.txt", "mime_type": "text/plain", "version": 1,
        "status": "pending", "error": None, "page_count": None, "indexed_at": None,
    }
    assert set(body) == {"id", "kb_id", "filename", "mime_type", "version", "status", "error", "page_count",
                         "created_at", "indexed_at", "supersedes_id", "is_latest"}  # capstone versioning


def test_upload_is_indexed_by_background_job(client, db, users, kbs) -> None:
    data = (CORPUS / "products" / "TL-55_torque_wrench_manual.pdf").read_bytes()
    response = upload(client, users["editor"], kbs["Products"], "TL-55_torque_wrench_manual.pdf", data)
    document_id = response.json()["id"]

    listed = client.get(f"/api/kbs/{kbs['Products'].id}/documents", headers=as_user(users["employee"])).json()
    [row] = [d for d in listed if d["id"] == document_id]
    assert (row["status"], row["error"], row["page_count"]) == ("indexed", None, 14)
    assert row["indexed_at"] is not None
    assert len(chunk_ids(db, document_id)) > 0


def test_file_is_stored_by_document_id(client, db, users, kbs, upload_dir) -> None:
    response = upload(client, users["editor"], kbs["Operations"], "../../app/main.py.txt")

    body = response.json()
    assert (response.status_code, body["filename"]) == (202, "main.py.txt")
    assert [p.name for p in upload_dir.iterdir()] == [f"{body['id']}.txt"]


def test_duplicate_upload_409(client, db, users, kbs) -> None:
    first = upload(client, users["editor"], kbs["Operations"]).json()
    response = upload(client, users["editor"], kbs["Operations"], "renamed_copy.txt")

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert (detail["code"], detail["document_id"]) == ("duplicate", first["id"])


def test_employee_upload_403(client, db, users, kbs, upload_dir) -> None:
    response = upload(client, users["employee"], kbs["General"])
    assert response.status_code == 403
    assert list(upload_dir.iterdir()) == []


def test_editor_upload_to_forbidden_kb_403(client, db, users, kbs) -> None:
    response = upload(client, users["editor"], kbs["IT-Restricted"])
    assert (response.status_code, response.json()["detail"]["code"]) == (403, "kb_forbidden")


def test_type_mismatch_415(client, db, users, kbs) -> None:
    response = upload(client, users["editor"], kbs["Products"], "fake.pdf", PNG)
    assert response.status_code == 415
    assert response.json() == {"detail": {"code": "type_mismatch",
                                          "message": "The file content does not match its extension."}}


def test_list_documents_needs_kb_access(client, db, users, kbs, indexed_doc) -> None:
    indexed_doc("IT-Restricted")
    general = indexed_doc("General")
    indexed_doc("General", status="deleted")
    employee = as_user(users["employee"])

    assert client.get(f"/api/kbs/{kbs['IT-Restricted'].id}/documents", headers=employee).status_code == 403
    listed = client.get(f"/api/kbs/{kbs['General'].id}/documents", headers=employee).json()
    assert [d["id"] for d in listed] == [str(general.id)]  # the deleted document is not listed


def test_delete_204_and_chunks_gone(client, db, users, kbs, upload_dir) -> None:
    document_id = upload(client, users["editor"], kbs["Operations"]).json()["id"]
    assert chunk_ids(db, document_id)

    response = client.delete(f"/api/documents/{document_id}", headers=as_user(users["editor"]))

    assert response.status_code == 204
    assert chunk_ids(db, document_id) == set()
    assert stored(db, document_id).status == "deleted"  # the row stays for audit and old citations
    assert list(upload_dir.iterdir()) == []
    listed = client.get(f"/api/kbs/{kbs['Operations'].id}/documents", headers=as_user(users["editor"])).json()
    assert document_id not in {d["id"] for d in listed}


def test_delete_while_processing_409(client, db, users, indexed_doc) -> None:
    doc = indexed_doc("Operations", status="processing")
    response = client.delete(f"/api/documents/{doc.id}", headers=as_user(users["editor"]))
    assert (response.status_code, response.json()["detail"]["code"]) == (409, "document_busy")
    assert stored(db, doc.id).status == "processing"


def test_reindex_202_keeps_chunk_count(client, db, users, kbs) -> None:
    document_id = upload(client, users["editor"], kbs["Operations"]).json()["id"]
    before = chunk_ids(db, document_id)

    response = client.post(f"/api/documents/{document_id}/reindex", headers=as_user(users["editor"]))

    assert (response.status_code, response.json()["status"]) == (202, "pending")
    after = chunk_ids(db, document_id)
    assert stored(db, document_id).status == "indexed"
    assert len(after) == len(before) and after.isdisjoint(before)  # replaced, not added


def test_reindex_pending_409(client, db, users, indexed_doc) -> None:
    doc = indexed_doc("Operations", status="pending")
    response = client.post(f"/api/documents/{doc.id}/reindex", headers=as_user(users["editor"]))
    assert (response.status_code, response.json()["detail"]["code"]) == (409, "document_busy")


def test_deleted_document_404(client, db, users, indexed_doc) -> None:
    doc = indexed_doc("Operations", status="deleted")
    editor = as_user(users["editor"])
    assert client.delete(f"/api/documents/{doc.id}", headers=editor).status_code == 404
    assert client.post(f"/api/documents/{doc.id}/reindex", headers=editor).status_code == 404


def test_editor_gets_404_for_document_in_forbidden_kb(client, db, users, indexed_doc) -> None:
    doc = indexed_doc("IT-Restricted")
    editor = as_user(users["editor"])
    assert client.delete(f"/api/documents/{doc.id}", headers=editor).status_code == 404
    assert client.post(f"/api/documents/{doc.id}/reindex", headers=editor).status_code == 404
    count = db.scalar(select(func.count()).select_from(Chunk).where(Chunk.document_id == doc.id))
    assert stored(db, doc.id).status == "indexed" and count == 2
