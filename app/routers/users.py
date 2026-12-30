from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_global
from ..models import ProjectMember, User
from ..permissions import GLOBAL_ADMIN, MANAGER, USERS_MANAGE
from ..schemas import DirectoryUser, PasswordReset, UserCreate, UserList, UserOut, UserUpdate
from ..security import hash_password, validate_new_password
from ..services import apply_changes, count_active_admins, record

router = APIRouter(prefix="/api/users", tags=["users"])


def _get_user_or_404(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "User not found")
    return user


@router.get("/directory", response_model=list[DirectoryUser])
def directory(
    q: str | None = Query(None, max_length=100),
    limit: int = Query(20, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Find active people by name, to add them to projects.

    Limited to administrators and project managers, since it reveals staff profile types.
    """
    is_manager_somewhere = db.scalar(
        select(ProjectMember.id).where(ProjectMember.user_id == user.id, ProjectMember.role == MANAGER).limit(1)
    ) is not None
    if user.global_role != GLOBAL_ADMIN and not is_manager_somewhere:
        raise HTTPException(403, "Only project managers and administrators can search staff")

    stmt = select(User).where(User.is_active.is_(True))
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(User.full_name).like(like), func.lower(User.email).like(like)))
    rows = db.scalars(stmt.order_by(User.full_name).limit(limit)).all()
    return [DirectoryUser.model_validate(u, from_attributes=True) for u in rows]


@router.get("", response_model=UserList)
def list_users(
    q: str | None = Query(None, max_length=100),
    professional_type: str | None = None,
    active: bool | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(require_global(USERS_MANAGE)),
    db: Session = Depends(get_db),
):
    stmt = select(User)
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(User.full_name).like(like), func.lower(User.email).like(like)))
    if professional_type:
        stmt = stmt.where(User.professional_type == professional_type)
    if active is not None:
        stmt = stmt.where(User.is_active.is_(active))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(User.full_name).offset(offset).limit(limit)).all()
    return UserList(items=[UserOut.model_validate(u) for u in rows], total=total)


@router.post("", response_model=UserOut, status_code=201)
def create_user(body: UserCreate, actor: User = Depends(require_global(USERS_MANAGE)), db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "A user with this email already exists")
    validate_new_password(body.password, email)

    data = body.model_dump(exclude={"email", "password"})
    user = User(
        email=email,
        password_hash=hash_password(body.password),
        must_change_password=True,  # the person sets their own password at first sign-in
        **data,
    )
    db.add(user)
    db.flush()
    record(db, actor, "user.create", "user", user.id,
           {"email": email, "global_role": body.global_role, "professional_type": body.professional_type})
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: int, _: User = Depends(require_global(USERS_MANAGE)), db: Session = Depends(get_db)):
    return UserOut.model_validate(_get_user_or_404(db, user_id))


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    body: UserUpdate,
    actor: User = Depends(require_global(USERS_MANAGE)),
    db: Session = Depends(get_db),
):
    user = _get_user_or_404(db, user_id)
    data = body.model_dump(exclude_unset=True)

    losing_admin = user.global_role == GLOBAL_ADMIN and (
        data.get("global_role") == "user" or data.get("is_active") is False
    )
    if losing_admin and user.id == actor.id:
        raise HTTPException(409, "You cannot remove your own admin access or deactivate yourself")
    if losing_admin and count_active_admins(db) <= 1:
        raise HTTPException(409, "The system must keep at least one active administrator")

    changed = apply_changes(user, data)
    if changed.get("is_active") is False:
        user.token_version += 1  # revoke any signed-in sessions immediately

    if changed:
        record(db, actor, "user.update", "user", user.id, changed)
        db.commit()
        db.refresh(user)
    return UserOut.model_validate(user)


@router.post("/{user_id}/reset-password", response_model=UserOut)
def reset_password(
    user_id: int,
    body: PasswordReset,
    actor: User = Depends(require_global(USERS_MANAGE)),
    db: Session = Depends(get_db),
):
    user = _get_user_or_404(db, user_id)
    validate_new_password(body.new_password, user.email)
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = True
    user.token_version += 1
    record(db, actor, "user.password_reset", "user", user.id)
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)
