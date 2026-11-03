"""Document versioning (Session 9 homework, needed by the capstone: AT-19 and the Lab 12 INC-3 fix).

The same filename in the same KB becomes the next version; retrieval uses the newest INDEXED version, so the old
version keeps answering while the new one is processing or failed. Real test database, jobs run in the test.
"""

from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import update

from app.models import Document
from tests.conftest import as_user

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("upload_dir", "background_db")]

CORPUS = Path(__file__).resolve().parents[2] / "data" / "corpus" / "meridian"
V1 = b"Remote work policy. Staff may work remotely two days per week."
V2 = b"Remote work policy. Staff may work remotely three days per week."


def upload(client, user, kb, filename: str, data: bytes, mime: str = "text/plain"):
    return client.post(f"/api/kbs/{kb.id}/documents", files={"file": (filename, data, mime)}, headers=as_user(user))


def found_documents(client, user, kb, query: str) -> set[str]:
    body = {"query": query, "kb_id": str(kb.id), "mode": "keyword", "top_k": 20}
    response = client.post("/api/search", json=body, headers=as_user(user))
    assert response.status_code == 200
    return {hit["document_id"] for hit in response.json()["results"]}


def listed(client, user, kb) -> dict[str, dict]:
    return {d["id"]: d for d in client.get(f"/api/kbs/{kb.id}/documents", headers=as_user(user)).json()}


def test_same_filename_is_the_next_version_and_supersedes_the_old_one(client, db, users, kbs) -> None:
    editor, kb = users["editor"], kbs["Operations"]
    first = upload(client, editor, kb, "remote_policy.txt", V1).json()
    second = upload(client, editor, kb, "remote_policy.txt", V2).json()

    assert (second["version"], second["supersedes_id"]) == (2, first["id"])
    docs = listed(client, editor, kb)
    assert docs[first["id"]]["is_latest"] is False and docs[second["id"]]["is_latest"] is True
    assert found_documents(client, editor, kb, "remote work policy days week") == {second["id"]}


def test_old_version_answers_while_the_new_one_is_processing(client, db, users, kbs) -> None:
    editor, kb = users["editor"], kbs["Operations"]
    first = upload(client, editor, kb, "remote_policy.txt", V1).json()
    second = upload(client, editor, kb, "remote_policy.txt", V2).json()
    db.execute(update(Document).where(Document.id == UUID(second["id"])).values(status="processing"))
    db.flush()

    assert found_documents(client, editor, kb, "remote work policy days week") == {first["id"]}
    assert listed(client, editor, kb)[first["id"]]["is_latest"] is True


def test_a_failed_version_keeps_the_old_one_and_a_good_copy_supersedes_both(client, db, users, kbs) -> None:
    """Lab 12 INC-3: a truncated PDF fails; the corrected copy with the same name becomes the next version."""
    editor, kb = users["editor"], kbs["General"]
    good = (CORPUS / "products" / "TL-55_torque_wrench_manual.pdf").read_bytes()
    first = upload(client, editor, kb, "safety_bulletin.pdf", good, "application/pdf").json()
    broken = upload(client, editor, kb, "safety_bulletin.pdf", good[:600], "application/pdf").json()

    docs = listed(client, editor, kb)
    assert (docs[broken["id"]]["status"], broken["version"]) == ("failed", 2)
    assert docs[first["id"]]["is_latest"] is True
    assert first["id"] in found_documents(client, editor, kb, "torque calibration")

    fixed_pdf = (CORPUS / "products" / "HB-7_helmet_manual.pdf").read_bytes()
    fixed = upload(client, editor, kb, "safety_bulletin.pdf", fixed_pdf, "application/pdf").json()

    assert (fixed["version"], fixed["supersedes_id"]) == (3, broken["id"])
    assert listed(client, editor, kb)[fixed["id"]]["status"] == "indexed"
    assert first["id"] not in found_documents(client, editor, kb, "torque calibration")
    assert fixed["id"] in found_documents(client, editor, kb, "helmet")


def test_unchanged_reupload_is_still_a_duplicate(client, db, users, kbs) -> None:
    editor, kb = users["editor"], kbs["Operations"]
    upload(client, editor, kb, "remote_policy.txt", V1)

    response = upload(client, editor, kb, "remote_policy.txt", V1)

    assert response.status_code == 409 and response.json()["detail"]["code"] == "duplicate"
