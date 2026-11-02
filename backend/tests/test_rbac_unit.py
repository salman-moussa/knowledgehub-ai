"""rbac.allowed_kb_ids() and rbac.require_kb_access() (Lab 09 step 1). Seed users and KBs in the test database."""

import pytest
from fastapi import HTTPException

from app.models import User
from app.services.security import rbac

pytestmark = pytest.mark.db

# The matrix from Lab 09 step 1: which knowledge bases each seed user may read.
EVERYONE = {"General", "Products", "Operations"}
MATRIX = {
    "admin": EVERYONE | {"IT-Restricted"},       # by role
    "editor": EVERYONE,                          # Operations department is not on the IT list
    "employee": EVERYONE,                        # Sales
    "employee2": EVERYONE,                       # HR
    "it_employee": EVERYONE | {"IT-Restricted"},  # by department IT
}


@pytest.mark.parametrize("user_key", list(MATRIX))
def test_matrix(user_key, db, users, kbs) -> None:
    names = {kb.id: name for name, kb in kbs.items()}
    allowed = rbac.allowed_kb_ids(users[user_key], db)
    assert {names[kb_id] for kb_id in allowed} == MATRIX[user_key]
    assert len(allowed) == len(set(allowed))


def test_null_department_matches_nothing(db, kbs, make_user) -> None:
    # Only the department list of IT-Restricted is not empty; a user without a department must not match it.
    guest = make_user(role="employee", department=None)
    names = {kb.id: name for name, kb in kbs.items()}
    assert {names[kb_id] for kb_id in rbac.allowed_kb_ids(guest, db)} == EVERYONE
    # A role that no KB lists and no department: nothing is readable (fail closed). Not saved, so any role works.
    nobody = User(email="nobody@meridian.example", password_hash="-", role="contractor", department=None)
    assert rbac.allowed_kb_ids(nobody, db) == []


def test_require_kb_access_raises_403_kb_forbidden(kbs) -> None:
    allowed = [kbs["General"].id]
    rbac.require_kb_access(kbs["General"].id, allowed)  # allowed: no exception
    with pytest.raises(HTTPException) as caught:
        rbac.require_kb_access(kbs["IT-Restricted"].id, allowed)
    assert caught.value.status_code == 403
    assert caught.value.detail == {"code": "kb_forbidden", "message": "You do not have access to this knowledge base."}
