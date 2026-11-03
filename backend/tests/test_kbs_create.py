"""POST /api/kbs (capstone): admins create the scratch knowledge base of the acceptance tests (Document 7, 3.2)."""

import pytest

from tests.conftest import as_user

pytestmark = pytest.mark.db

ACCEPTANCE_KB = {"name": "Acceptance", "description": "acceptance tests",
                 "allowed_roles": ["admin", "editor", "employee"], "allowed_departments": []}


def test_admin_creates_a_kb_that_its_roles_can_list(client, db, users) -> None:
    response = client.post("/api/kbs", json=ACCEPTANCE_KB, headers=as_user(users["admin"]))

    assert response.status_code == 201
    assert response.json()["name"] == "Acceptance"
    listed = client.get("/api/kbs", headers=as_user(users["employee"])).json()
    assert response.json()["id"] in [kb["id"] for kb in listed]


def test_a_department_only_kb_stays_hidden_from_other_departments(client, db, users) -> None:
    body = {"name": "HR scratch", "allowed_departments": ["HR"]}
    created = client.post("/api/kbs", json=body, headers=as_user(users["admin"])).json()

    hr_ids = [kb["id"] for kb in client.get("/api/kbs", headers=as_user(users["employee2"])).json()]
    sales_ids = [kb["id"] for kb in client.get("/api/kbs", headers=as_user(users["employee"])).json()]
    assert created["id"] in hr_ids and created["id"] not in sales_ids


@pytest.mark.parametrize(("user", "status"), [("editor", 403), ("employee", 403), (None, 401)])
def test_only_admins_create(client, db, users, user, status) -> None:
    headers = as_user(users[user]) if user else {}

    assert client.post("/api/kbs", json=ACCEPTANCE_KB, headers=headers).status_code == status


def test_duplicate_name_is_409_and_bad_bodies_422(client, db, users) -> None:
    headers = as_user(users["admin"])

    duplicate = client.post("/api/kbs", json={"name": "General"}, headers=headers)
    assert duplicate.status_code == 409 and duplicate.json()["detail"]["code"] == "kb_exists"
    assert client.post("/api/kbs", json={"name": "  "}, headers=headers).status_code == 422
    assert client.post("/api/kbs", json={"name": "X", "allowed_roles": ["guest"]}, headers=headers).status_code == 422
