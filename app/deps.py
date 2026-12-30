"""FastAPI dependencies: who is calling, and what they may do."""

from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_db
from .models import Project, ProjectMember, User
from .permissions import global_permissions, project_permissions
from .security import decode_token

bearer = HTTPBearer(auto_error=False)

# While a password change is pending, only these endpoints work.
PASSWORD_CHANGE_EXEMPT = {"/api/auth/me", "/api/auth/change-password"}


def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise HTTPException(401, "Not signed in")
    try:
        payload = decode_token(creds.credentials)
    except jwt.PyJWTError:
        raise HTTPException(401, "Session expired. Please sign in again.")

    user = db.get(User, int(payload["sub"]))
    if user is None or not user.is_active or payload.get("tv") != user.token_version:
        raise HTTPException(401, "Session is no longer valid. Please sign in again.")

    if user.must_change_password and request.url.path not in PASSWORD_CHANGE_EXEMPT:
        raise HTTPException(403, {
            "code": "password_change_required",
            "message": "You must change your temporary password before continuing.",
        })
    return user


def require_global(permission: str):
    """Dependency: the caller must hold a system-wide permission (e.g. users.manage)."""

    def dependency(user: User = Depends(get_current_user)) -> User:
        if permission not in global_permissions(user):
            raise HTTPException(403, "You do not have permission to do this")
        return user

    return dependency


@dataclass(frozen=True)
class ProjectAccess:
    project: Project
    role: str | None
    permissions: frozenset[str]


def load_project_access(db: Session, user: User, project_id: int) -> ProjectAccess:
    project = db.get(Project, project_id)
    membership = db.scalar(
        select(ProjectMember).where(ProjectMember.project_id == project_id, ProjectMember.user_id == user.id)
    )
    role = membership.role if membership else None
    perms = project_permissions(user, role)
    # Non-members get 404, not 403, so project existence is not leaked.
    if project is None or not perms:
        raise HTTPException(404, "Project not found")
    return ProjectAccess(project=project, role=role, permissions=frozenset(perms))


def project_access(project_id: int, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)) -> ProjectAccess:
    return load_project_access(db, user, project_id)


def require_project_perm(permission: str):
    """Dependency: the caller must hold this permission inside the project in the URL."""

    def dependency(project_id: int, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)) -> ProjectAccess:
        access = load_project_access(db, user, project_id)
        if permission not in access.permissions:
            raise HTTPException(403, "Your role in this project does not allow this action")
        return access

    return dependency
