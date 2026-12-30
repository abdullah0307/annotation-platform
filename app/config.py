"""Runtime settings. Everything can be overridden with ANNOT_* environment variables."""

import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("ANNOT_DATA_DIR", BASE_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
STATIC_DIR = BASE_DIR / "static"

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.environ.get("ANNOT_DATABASE_URL", f"sqlite:///{DATA_DIR / 'app.db'}")


def _load_secret_key() -> str:
    """Use ANNOT_SECRET_KEY if set. Otherwise keep one random key in the data folder,
    so restarting the server does not sign everyone out."""
    from_env = os.environ.get("ANNOT_SECRET_KEY")
    if from_env:
        return from_env
    key_file = DATA_DIR / "secret.key"
    if key_file.exists():
        return key_file.read_text().strip()
    key = secrets.token_urlsafe(48)
    key_file.write_text(key)
    key_file.chmod(0o600)
    return key


SECRET_KEY = _load_secret_key()
TOKEN_TTL_MINUTES = int(os.environ.get("ANNOT_TOKEN_TTL_MINUTES", "480"))

ADMIN_EMAIL = os.environ.get("ANNOT_ADMIN_EMAIL", "admin@example.org")
ADMIN_PASSWORD = os.environ.get("ANNOT_ADMIN_PASSWORD")  # if unset, a random one is printed once

MIN_PASSWORD_LENGTH = 12
MAX_UPLOAD_BYTES = int(os.environ.get("ANNOT_MAX_UPLOAD_MB", "500")) * 1024 * 1024

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
