from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import User, utcnow
from ..permissions import global_permissions
from ..schemas import LoginIn, LoginOut, MeOut, PasswordChange, SelfUpdate, UserOut
from ..security import create_access_token, hash_password, validate_new_password, verify_password
from ..services import apply_changes, record

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        if user is not None:
            record(db, user, "auth.login_failed", "user", user.id)
            db.commit()
        raise HTTPException(401, "Invalid email or password")
    if not user.is_active:
        raise HTTPException(401, "Invalid email or password")

    user.last_login_at = utcnow()
    record(db, user, "auth.login", "user", user.id)
    db.commit()
    return LoginOut(access_token=create_access_token(user), user=UserOut.model_validate(user))


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(get_current_user)):
    return MeOut(
        user=UserOut.model_validate(user),
        global_permissions=sorted(global_permissions(user)),
    )


@router.patch("/me", response_model=UserOut)
def update_me(body: SelfUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Users can edit their own contact and workplace details only. Role, profile
    # type and licence are set by an admin so they cannot be self-granted.
    changed = apply_changes(user, body.model_dump(exclude_unset=True))
    if changed:
        record(db, user, "profile.update_self", "user", user.id, changed)
        db.commit()
        db.refresh(user)
    return UserOut.model_validate(user)


@router.post("/change-password", response_model=LoginOut)
def change_password(body: PasswordChange, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    validate_new_password(body.new_password, user.email)

    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    user.token_version += 1  # signs out every other session
    record(db, user, "auth.password_changed", "user", user.id)
    db.commit()
    return LoginOut(access_token=create_access_token(user), user=UserOut.model_validate(user))
