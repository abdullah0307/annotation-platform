"""The reset-admin maintenance command, run as a real subprocess against a temporary data folder."""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import bcrypt
import pytest

ROOT = Path(__file__).resolve().parent.parent
INITIAL = "Initial-Pass-123"
ADMIN_EMAIL = "owner@clinic.test"


def _env(data_dir: Path) -> dict:
    return {
        **os.environ,
        "ANNOT_DATA_DIR": str(data_dir),
        "ANNOT_ADMIN_EMAIL": ADMIN_EMAIL,
        "ANNOT_ADMIN_PASSWORD": INITIAL,
        "ANNOT_SECRET_KEY": "cli-test-secret-0123456789abcdef0123456789abcdef",
    }


def _cli(data_dir: Path, *args: str, stdin: str = ""):
    # start_new_session gives the child no controlling terminal, so getpass reads the piped input.
    return subprocess.run(
        [sys.executable, "-m", "app.cli", *args],
        cwd=ROOT, env=_env(data_dir), input=stdin, capture_output=True, text=True,
        start_new_session=True, timeout=60,
    )


def _bootstrap(data_dir: Path) -> None:
    code = (
        "from app.database import Base, SessionLocal, engine\n"
        "from app.main import bootstrap_admin\n"
        "Base.metadata.create_all(engine)\n"
        "with SessionLocal() as db:\n"
        "    bootstrap_admin(db)\n"
    )
    res = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=_env(data_dir),
                         capture_output=True, text=True, start_new_session=True, timeout=60)
    assert res.returncode == 0, res.stderr


def _row(data_dir: Path, sql: str, *params):
    con = sqlite3.connect(data_dir / "app.db")
    try:
        return con.execute(sql, params).fetchone()
    finally:
        con.close()


@pytest.fixture
def data_dir(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    _bootstrap(folder)
    return folder


def test_reset_sets_new_password_and_keeps_data(data_dir):
    res = _cli(data_dir, "reset-admin", stdin="Brand-New-Pass-99\nBrand-New-Pass-99\n")
    assert res.returncode == 0, res.stdout + res.stderr
    assert ADMIN_EMAIL in res.stdout

    password_hash, must_change, token_version = _row(
        data_dir, "select password_hash, must_change_password, token_version from users where email = ?", ADMIN_EMAIL)
    assert bcrypt.checkpw(b"Brand-New-Pass-99", password_hash.encode())
    assert not bcrypt.checkpw(INITIAL.encode(), password_hash.encode())
    assert must_change == 0
    assert token_version == 1  # open sessions with the old password are ended
    assert _row(data_dir, "select count(*) from audit_log where action = 'admin.password_reset_cli'")[0] == 1


def test_mismatched_passwords_change_nothing(data_dir):
    before = _row(data_dir, "select password_hash from users where email = ?", ADMIN_EMAIL)[0]
    res = _cli(data_dir, "reset-admin", stdin="Another-Pass-1234\nDifferent-Pass-1234\n")
    assert res.returncode == 1
    assert "do not match" in res.stdout
    assert _row(data_dir, "select password_hash from users where email = ?", ADMIN_EMAIL)[0] == before


def test_weak_password_is_refused(data_dir):
    before = _row(data_dir, "select password_hash from users where email = ?", ADMIN_EMAIL)[0]
    res = _cli(data_dir, "reset-admin", stdin="short1\nshort1\n")
    assert res.returncode == 1
    assert "Password must contain" in res.stdout
    assert _row(data_dir, "select password_hash from users where email = ?", ADMIN_EMAIL)[0] == before


def test_new_email_is_applied_and_normalised(data_dir):
    res = _cli(data_dir, "reset-admin", "--new-email", "Boss@Clinic.test",
               stdin="Newer-Pass-12345\nNewer-Pass-12345\n")
    assert res.returncode == 0, res.stdout + res.stderr
    assert _row(data_dir, "select email from users where global_role = 'admin'")[0] == "boss@clinic.test"


def test_reports_when_no_admin_exists(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    res = _cli(empty, "reset-admin", stdin="")
    assert res.returncode == 1
    assert "No administrator account exists" in res.stdout
