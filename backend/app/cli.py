"""Admin commands for a deployed KnowledgeHub (Session 11).

    python -m app.cli set-password EMAIL [--password-stdin]
    python -m app.cli create-user EMAIL --role employee [--department Sales] [--password-stdin]

The password is typed twice without echo, or read from the first line of standard input with --password-stdin.
It is never a command-line argument, so it does not end up in the shell history or the process list.
In production: dcp exec backend python -m app.cli set-password admin@meridian.example
"""

import argparse
import getpass
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import USER_ROLES, User
from app.services.security.auth import hash_password

MIN_PASSWORD_LENGTH = 12


class CliError(Exception):
    """A problem the operator can fix; printed without a traceback."""


def read_password(email: str, from_stdin: bool) -> str:
    if from_stdin:
        password = sys.stdin.readline().rstrip("\r\n")
    else:
        password = getpass.getpass(f"New password for {email}: ")
        if getpass.getpass("Repeat: ") != password:
            raise CliError("the two passwords differ")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise CliError(f"the password needs at least {MIN_PASSWORD_LENGTH} characters")
    return password


def find_user(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.strip().lower()))


def set_password(db: Session, email: str, password: str) -> None:
    user = find_user(db, email)
    if user is None:
        raise CliError(f"no user with the email {email}")
    user.password_hash = hash_password(password)
    db.commit()


def create_user(db: Session, email: str, password: str, role: str, department: str | None) -> User:
    if find_user(db, email) is not None:
        raise CliError(f"a user with the email {email} exists already; use set-password")
    user = User(email=email.strip().lower(), password_hash=hash_password(password), role=role, department=department)
    db.add(user)
    db.commit()
    return user


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="KnowledgeHub admin commands")
    commands = parser.add_subparsers(dest="command", required=True)
    set_cmd = commands.add_parser("set-password", help="replace the password of an existing user")
    set_cmd.add_argument("email")
    set_cmd.add_argument("--password-stdin", action="store_true", help="read the password from standard input")
    create_cmd = commands.add_parser("create-user", help="add a user")
    create_cmd.add_argument("email")
    create_cmd.add_argument("--role", choices=USER_ROLES, default="employee")
    create_cmd.add_argument("--department")
    create_cmd.add_argument("--password-stdin", action="store_true", help="read the password from standard input")
    args = parser.parse_args(argv)

    try:
        password = read_password(args.email, args.password_stdin)
        with SessionLocal() as db:
            if args.command == "set-password":
                set_password(db, args.email, password)
                print(f"password updated for {args.email}")
            else:
                user = create_user(db, args.email, password, args.role, args.department)
                print(f"user created: {user.email} ({user.role})")
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
