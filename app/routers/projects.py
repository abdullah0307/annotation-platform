from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ProjectAccess, get_current_user, project_access, require_global, require_project_perm
from ..models import Annotation, LabelClass, Project, ProjectMember, User
from ..permissions import (
    DATA_VIEW,
    MANAGER,
    PROJECT_MANAGE,
    PROJECTS_CREATE,
    PROJECTS_VIEW_ALL,
    global_permissions,
    membership_problem,
    project_permissions,
)
from ..schemas import ClassCreate, ClassOut, MemberOut, MemberSet, ProjectCreate, ProjectOut, ProjectUpdate
from ..services import apply_changes, count_managers, ensure_writable, record

router = APIRouter(prefix="/api/projects", tags=["projects"])


def _project_out(project: Project, role: str | None, user: User) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        name=project.name,
        description=project.description,
        modality=project.modality,
        ethics_reference=project.ethics_reference,
        status=project.status,
        created_at=project.created_at,
        my_role=role,
        my_permissions=sorted(project_permissions(user, role)),
    )


def _member_out(membership: ProjectMember, user: User) -> MemberOut:
    return MemberOut(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        professional_type=user.professional_type,
        credentials_verified=user.credentials_verified,
        is_active=user.is_active,
        role=membership.role,
        added_at=membership.added_at,
    )


def _get_member(db: Session, project_id: int, user_id: int) -> ProjectMember | None:
    return db.scalar(select(ProjectMember).where(
        ProjectMember.project_id == project_id, ProjectMember.user_id == user_id))


# ---- Projects ---------------------------------------------------------------

@router.get("", response_model=list[ProjectOut])
def list_projects(
    status: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Project, ProjectMember.role)
        .select_from(Project)
        .outerjoin(ProjectMember, and_(ProjectMember.project_id == Project.id, ProjectMember.user_id == user.id))
    )
    if PROJECTS_VIEW_ALL not in global_permissions(user):
        stmt = stmt.where(ProjectMember.role.is_not(None))
    if status:
        stmt = stmt.where(Project.status == status)
    rows = db.execute(stmt.order_by(Project.name)).all()
    return [_project_out(project, role, user) for project, role in rows]


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(
    body: ProjectCreate,
    actor: User = Depends(require_global(PROJECTS_CREATE)),
    db: Session = Depends(get_db),
):
    name = body.name.strip()
    if db.scalar(select(Project.id).where(func.lower(Project.name) == name.lower())):
        raise HTTPException(409, "A project with this name already exists")

    project = Project(
        name=name,
        description=body.description,
        modality=body.modality,
        ethics_reference=body.ethics_reference,
        status="active",
        created_by_id=actor.id,
    )
    db.add(project)
    db.flush()

    if body.manager_id is not None:
        manager = db.get(User, body.manager_id)
        if manager is None:
            raise HTTPException(422, "Manager user not found")
        problem = membership_problem(manager, MANAGER)
        if problem:
            raise HTTPException(422, problem)
        db.add(ProjectMember(project_id=project.id, user_id=manager.id, role=MANAGER))

    record(db, actor, "project.create", "project", project.id,
           {"name": name, "modality": body.modality, "manager_id": body.manager_id})
    db.commit()
    db.refresh(project)
    return _project_out(project, None, actor)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(access: ProjectAccess = Depends(project_access), user: User = Depends(get_current_user)):
    return _project_out(access.project, access.role, user)


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(
    body: ProjectUpdate,
    access: ProjectAccess = Depends(require_project_perm(PROJECT_MANAGE)),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = access.project
    data = body.model_dump(exclude_unset=True)

    if "name" in data and data["name"]:
        data["name"] = data["name"].strip()
        clash = db.scalar(select(Project.id).where(
            func.lower(Project.name) == data["name"].lower(), Project.id != project.id))
        if clash:
            raise HTTPException(409, "A project with this name already exists")

    # Archiving is allowed on an archived project and un-archiving too; other edits need it active.
    if set(data) - {"status"}:
        ensure_writable(project)

    changed = apply_changes(project, data)
    if changed:
        record(db, user, "project.update", "project", project.id, changed)
        db.commit()
        db.refresh(project)
    return _project_out(project, access.role, user)


# ---- Members ----------------------------------------------------------------

@router.get("/{project_id}/members", response_model=list[MemberOut])
def list_members(
    access: ProjectAccess = Depends(require_project_perm(PROJECT_MANAGE)),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(ProjectMember, User)
        .join(User, User.id == ProjectMember.user_id)
        .where(ProjectMember.project_id == access.project.id)
        .order_by(User.full_name)
    ).all()
    return [_member_out(membership, user) for membership, user in rows]


@router.put("/{project_id}/members/{user_id}", response_model=MemberOut)
def set_member(
    user_id: int,
    body: MemberSet,
    access: ProjectAccess = Depends(require_project_perm(PROJECT_MANAGE)),
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = access.project
    ensure_writable(project)

    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(404, "User not found")
    problem = membership_problem(target, body.role)
    if problem:
        raise HTTPException(422, problem)

    membership = _get_member(db, project.id, target.id)
    if membership is None:
        membership = ProjectMember(project_id=project.id, user_id=target.id, role=body.role)
        db.add(membership)
        previous = None
    else:
        if membership.role == MANAGER and body.role != MANAGER and count_managers(db, project.id) <= 1:
            raise HTTPException(409, "A project must keep at least one manager")
        previous = membership.role
        membership.role = body.role

    record(db, actor, "project.member_set", "project", project.id,
           {"user_id": target.id, "from": previous, "to": body.role})
    db.commit()
    db.refresh(membership)
    return _member_out(membership, target)


@router.delete("/{project_id}/members/{user_id}", status_code=204)
def remove_member(
    user_id: int,
    access: ProjectAccess = Depends(require_project_perm(PROJECT_MANAGE)),
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = access.project
    ensure_writable(project)
    membership = _get_member(db, project.id, user_id)
    if membership is None:
        raise HTTPException(404, "This person is not a member of the project")
    if membership.role == MANAGER and count_managers(db, project.id) <= 1:
        raise HTTPException(409, "A project must keep at least one manager")

    db.delete(membership)
    record(db, actor, "project.member_removed", "project", project.id,
           {"user_id": user_id, "role": membership.role})
    db.commit()
    return Response(status_code=204)


# ---- Label classes ----------------------------------------------------------

@router.get("/{project_id}/classes", response_model=list[ClassOut])
def list_classes(access: ProjectAccess = Depends(require_project_perm(DATA_VIEW)), db: Session = Depends(get_db)):
    rows = db.scalars(select(LabelClass).where(LabelClass.project_id == access.project.id)
                       .order_by(LabelClass.name)).all()
    return [ClassOut(id=c.id, name=c.name, colour=c.colour) for c in rows]


@router.post("/{project_id}/classes", response_model=ClassOut, status_code=201)
def create_class(
    body: ClassCreate,
    access: ProjectAccess = Depends(require_project_perm(PROJECT_MANAGE)),
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_writable(access.project)
    name = body.name.strip()
    if db.scalar(select(LabelClass.id).where(LabelClass.project_id == access.project.id,
                                             func.lower(LabelClass.name) == name.lower())):
        raise HTTPException(409, "A class with this name already exists in the project")
    label = LabelClass(project_id=access.project.id, name=name, colour=body.colour)
    db.add(label)
    db.flush()
    record(db, actor, "project.class_create", "project", access.project.id, {"name": name})
    db.commit()
    return ClassOut(id=label.id, name=label.name, colour=label.colour)


@router.delete("/{project_id}/classes/{class_id}", status_code=204)
def delete_class(
    class_id: int,
    access: ProjectAccess = Depends(require_project_perm(PROJECT_MANAGE)),
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_writable(access.project)
    label = db.get(LabelClass, class_id)
    if label is None or label.project_id != access.project.id:
        raise HTTPException(404, "Class not found")
    used = db.scalar(select(func.count()).select_from(Annotation).where(Annotation.label_id == label.id)) or 0
    if used:
        raise HTTPException(409, f"This class is used by {used} annotation(s). Delete those annotations first.")
    db.delete(label)
    record(db, actor, "project.class_delete", "project", access.project.id, {"name": label.name})
    db.commit()
    return Response(status_code=204)
