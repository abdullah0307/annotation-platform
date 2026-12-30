import logging
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models  # noqa: F401  (registers tables)
from .config import ADMIN_EMAIL, ADMIN_PASSWORD, STATIC_DIR
from .database import Base, SessionLocal, engine
from .models import User
from .permissions import GLOBAL_ADMIN
from .routers import annotations, audit_log, auth, items, meta, projects, users
from .security import hash_password

logger = logging.getLogger("annotation")


def bootstrap_admin(db: Session) -> None:
    """On first start, create the administrator so someone can sign in and create users."""
    has_admin = db.scalar(select(func.count()).select_from(User).where(User.global_role == GLOBAL_ADMIN))
    if has_admin:
        return
    password = ADMIN_PASSWORD or secrets.token_urlsafe(16)
    db.add(User(
        email=ADMIN_EMAIL.strip().lower(),
        full_name="System Administrator",
        password_hash=hash_password(password),
        global_role=GLOBAL_ADMIN,
        professional_type="other",
        must_change_password=True,
    ))
    db.commit()
    if ADMIN_PASSWORD is None:
        logger.warning("Created administrator %s with temporary password: %s (change it at first sign-in)",
                       ADMIN_EMAIL, password)
    else:
        logger.info("Created administrator %s", ADMIN_EMAIL)


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        bootstrap_admin(db)
    yield


app = FastAPI(title="Medical Annotation Platform", version="0.2.0", lifespan=lifespan)

for router in (auth.router, users.router, projects.router, items.router, annotations.router,
               audit_log.router, meta.router):
    app.include_router(router)

class NoCacheStaticFiles(StaticFiles):
    """Browsers re-check the page, script and stylesheet files, so an update is never hidden behind an old copy."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/", NoCacheStaticFiles(directory=STATIC_DIR, html=True), name="static")
