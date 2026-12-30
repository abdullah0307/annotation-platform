"""Maintenance commands, run from the project folder:  ./run.sh reset-admin

reset-admin sets a new password for the system administrator without deleting any data.
The password is typed privately (not shown on screen and not stored in shell history).
"""

import argparse
import getpass
import re
import sys

from fastapi import HTTPException
from sqlalchemy import func, select

from . import models  # noqa: F401  (registers tables)
from .database import Base, SessionLocal, engine
from .models import User
from .permissions import GLOBAL_ADMIN
from .schemas import EMAIL_PATTERN
from .security import hash_password, validate_new_password
from .services import record


def reset_admin(email: str | None, new_email: str | None) -> int:
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        admins = list(db.scalars(select(User).where(User.global_role == GLOBAL_ADMIN)).all())
        if not admins:
            print("No administrator account exists yet. Start the server once to create one.")
            return 1

        if email:
            matches = [a for a in admins if a.email == email.strip().lower()]
            if not matches:
                print(f"No administrator has the email {email}. Administrators: "
                      + ", ".join(a.email for a in admins))
                return 1
            admin = matches[0]
        elif len(admins) == 1:
            admin = admins[0]
        else:
            print("More than one administrator exists. Pass --email to choose one.")
            return 1

        print(f"Resetting the password for {admin.email}")
        password = getpass.getpass("New password (12+ characters, letters and numbers): ")
        if getpass.getpass("Type the new password again: ") != password:
            print("The two passwords do not match. Nothing was changed.")
            return 1
        try:
            validate_new_password(password, admin.email)
        except HTTPException as err:
            print(f"{err.detail}. Nothing was changed.")
            return 1

        changes: dict = {"password": "reset"}
        if new_email:
            candidate = new_email.strip().lower()
            if not re.match(EMAIL_PATTERN, candidate):
                print("That new email address is not valid. Nothing was changed.")
                return 1
            taken = db.scalar(select(func.count()).select_from(User)
                              .where(User.email == candidate, User.id != admin.id))
            if taken:
                print("Another account already uses that email. Nothing was changed.")
                return 1
            changes["email"] = candidate
            admin.email = candidate

        admin.password_hash = hash_password(password)
        admin.must_change_password = False  # the person choosing it here is the one who will use it
        admin.is_active = True
        admin.token_version += 1  # ends any sessions still open with the old password
        record(db, None, "admin.password_reset_cli", "user", admin.id, {"email": admin.email, **changes})
        db.commit()

        print(f"Done. Sign in at the Annotation Platform with {admin.email} and the new password.")
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="annotation-cli", description="Maintenance commands.")
    commands = parser.add_subparsers(dest="command", required=True)

    reset = commands.add_parser("reset-admin", help="Set a new administrator password (keeps all data).")
    reset.add_argument("--email", help="Which administrator to reset, if there is more than one.")
    reset.add_argument("--new-email", help="Also change the administrator's email address.")

    args = parser.parse_args(argv)
    if args.command == "reset-admin":
        return reset_admin(args.email, args.new_email)
    return 1


if __name__ == "__main__":
    sys.exit(main())
