"""Admin CLI (Session 11): replace seeded passwords and add users on a deployed server."""

import io

import pytest
from sqlalchemy.orm import Session

from app import cli
from app.models import User
from app.services.security.auth import authenticate

pytestmark = pytest.mark.db

NEW_PASSWORD = "a-long-test-password-1"  # test value only


def test_set_password_replaces_the_hash(db: Session, users: dict[str, User]) -> None:
    old_hash = users["admin"].password_hash
    cli.set_password(db, "Admin@Meridian.example", NEW_PASSWORD)
    assert users["admin"].password_hash != old_hash
    assert authenticate(db, "admin@meridian.example", NEW_PASSWORD) is not None
    with pytest.raises(cli.CliError, match="no user"):
        cli.set_password(db, "nobody@meridian.example", NEW_PASSWORD)


def test_create_user_refuses_an_existing_email(db: Session, users: dict[str, User]) -> None:
    user = cli.create_user(db, "new.editor@meridian.example", NEW_PASSWORD, "editor", "Operations")
    assert (user.role, user.department) == ("editor", "Operations")
    assert authenticate(db, "new.editor@meridian.example", NEW_PASSWORD) is not None
    with pytest.raises(cli.CliError, match="exists already"):
        cli.create_user(db, "editor@meridian.example", NEW_PASSWORD, "editor", None)


def test_short_password_from_stdin_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("short\n"))
    assert cli.main(["set-password", "admin@meridian.example", "--password-stdin"]) == 1
    assert "at least 12 characters" in capsys.readouterr().err
