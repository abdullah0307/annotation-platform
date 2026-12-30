"""Annotation workspace: choose the annotation type, open images, save what an annotator drew."""

import json
import math
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ProjectAccess, get_current_user, require_project_perm
from ..models import Annotation, DataItem, LabelClass, ProjectTask, User
from ..permissions import DATA_ANNOTATE, DATA_VIEW, PROJECT_MANAGE
from ..services import ensure_writable, record

router = APIRouter(prefix="/api/projects/{project_id}", tags=["annotation"])

TASKS = {
    "classification": {"name": "Classification", "help": "Each image gets one label.", "shape": "class"},
    "detection": {"name": "Object detection", "help": "Draw a labelled box around each object.", "shape": "box"},
    "polygon": {"name": "Segmentation", "help": "Outline each object with a polygon.", "shape": "polygon"},
    "keypoint": {"name": "Keypoints", "help": "Place labelled points on landmarks.", "shape": "point"},
}
MAX_SHAPES = 1000
MAX_CORNERS = 500
TOLERANCE = 1e-6


class TaskIn(BaseModel):
    task_type: str = Field(pattern="^(classification|detection|polygon|keypoint)$")


class ShapeIn(BaseModel):
    label_id: int
    geometry: dict[str, Any]


class AnnotationIn(BaseModel):
    class_id: int | None = None
    shapes: list[ShapeIn] = Field(default_factory=list, max_length=MAX_SHAPES)


def _task_type(db: Session, project_id: int) -> str | None:
    return db.scalar(select(ProjectTask.task_type).where(ProjectTask.project_id == project_id))


def _load_item(db: Session, project_id: int, item_id: int) -> DataItem:
    item = db.get(DataItem, item_id)
    if item is None or item.project_id != project_id:
        raise HTTPException(404, "File not found in this project")
    return item


def _fraction(value: Any, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise HTTPException(422, f"{name} must be a number")
    if not math.isfinite(number) or number < -TOLERANCE or number > 1 + TOLERANCE:
        raise HTTPException(422, f"{name} must be between 0 and 1, inside the image")
    return min(max(number, 0.0), 1.0)


def _corner(pair: Any) -> list[float]:
    if not isinstance(pair, list) or len(pair) != 2:
        raise HTTPException(422, "Each corner needs an x and a y")
    return [_fraction(pair[0], "x"), _fraction(pair[1], "y")]


def _clean_shape(task: str, geometry: dict[str, Any]) -> dict[str, Any]:
    if task == "detection":
        x, y = _fraction(geometry.get("x"), "x"), _fraction(geometry.get("y"), "y")
        w, h = _fraction(geometry.get("w"), "width"), _fraction(geometry.get("h"), "height")
        if w <= 0 or h <= 0:
            raise HTTPException(422, "A box needs a width and a height above zero")
        if x + w > 1 + TOLERANCE or y + h > 1 + TOLERANCE:
            raise HTTPException(422, "A box must stay inside the image")
        return {"x": x, "y": y, "w": w, "h": h}
    if task == "polygon":
        corners = geometry.get("points")
        if not isinstance(corners, list) or not 3 <= len(corners) <= MAX_CORNERS:
            raise HTTPException(422, f"A polygon needs between 3 and {MAX_CORNERS} corners")
        return {"points": [_corner(c) for c in corners]}
    if task == "keypoint":
        return {"x": _fraction(geometry.get("x"), "x"), "y": _fraction(geometry.get("y"), "y")}
    raise HTTPException(422, "This project does not use shapes")


@router.get("/task")
def get_task(access: ProjectAccess = Depends(require_project_perm(DATA_VIEW)), db: Session = Depends(get_db)):
    return {"task_type": _task_type(db, access.project.id), "tasks": TASKS}


@router.put("/task")
def set_task(
    body: TaskIn,
    access: ProjectAccess = Depends(require_project_perm(PROJECT_MANAGE)),
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = access.project
    ensure_writable(project)
    previous = _task_type(db, project.id)
    if previous and previous != body.task_type:
        used = db.scalar(select(func.count()).select_from(Annotation).where(Annotation.project_id == project.id))
        if used:
            raise HTTPException(409, "Annotations already exist for this project, so its type cannot change. "
                                     "Create a new project for a different task.")
    row = db.scalar(select(ProjectTask).where(ProjectTask.project_id == project.id))
    if row is None:
        db.add(ProjectTask(project_id=project.id, task_type=body.task_type))
    else:
        row.task_type = body.task_type
    record(db, actor, "project.task_set", "project", project.id, {"from": previous, "to": body.task_type})
    db.commit()
    return {"task_type": body.task_type}


@router.get("/workspace")
def workspace(
    access: ProjectAccess = Depends(require_project_perm(DATA_VIEW)),
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = access.project
    task = _task_type(db, project.id)
    classes = db.scalars(select(LabelClass).where(LabelClass.project_id == project.id)
                         .order_by(LabelClass.name)).all()
    items = db.scalars(select(DataItem).where(DataItem.project_id == project.id)
                       .order_by(DataItem.filename)).all()
    mine = set(db.scalars(select(Annotation.item_id).where(
        Annotation.project_id == project.id, Annotation.annotator_id == actor.id)))
    return {
        "project": {"id": project.id, "name": project.name, "status": project.status},
        "task_type": task,
        "task": TASKS.get(task) if task else None,
        "can_annotate": DATA_ANNOTATE in access.permissions and project.status == "active",
        "classes": [{"id": c.id, "name": c.name, "colour": c.colour} for c in classes],
        "items": [{"id": i.id, "filename": i.filename, "kind": i.kind, "annotated": i.id in mine} for i in items],
    }


@router.get("/items/{item_id}/annotations")
def get_annotations(
    item_id: int,
    access: ProjectAccess = Depends(require_project_perm(DATA_VIEW)),
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = _load_item(db, access.project.id, item_id)
    rows = db.scalars(select(Annotation).where(
        Annotation.project_id == access.project.id,
        Annotation.item_id == item.id,
        Annotation.annotator_id == actor.id,
    ).order_by(Annotation.id)).all()
    class_id = None
    shapes = []
    for row in rows:
        if row.shape == "class":
            class_id = row.label_id
        else:
            shapes.append({"label_id": row.label_id, "geometry": json.loads(row.geometry)})
    return {"item_id": item.id, "class_id": class_id, "shapes": shapes}


@router.put("/items/{item_id}/annotations")
def save_annotations(
    item_id: int,
    body: AnnotationIn,
    access: ProjectAccess = Depends(require_project_perm(DATA_ANNOTATE)),
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Replace this annotator's labels on one image. Everything is checked before anything is written."""
    project = access.project
    ensure_writable(project)
    task = _task_type(db, project.id)
    if task is None:
        raise HTTPException(409, "The project manager has not chosen an annotation type yet")
    item = _load_item(db, project.id, item_id)
    if item.kind != "image":
        raise HTTPException(409, "DICOM and NIfTI volumes cannot be annotated yet. Only images can be annotated for now.")

    label_ids = set(db.scalars(select(LabelClass.id).where(LabelClass.project_id == project.id)))
    rows: list[Annotation] = []
    if task == "classification":
        if body.shapes:
            raise HTTPException(422, "Classification gives one label to the whole image, so remove the shapes")
        if body.class_id is not None:
            if body.class_id not in label_ids:
                raise HTTPException(422, "That label does not belong to this project")
            rows.append(Annotation(project_id=project.id, item_id=item.id, annotator_id=actor.id,
                                   label_id=body.class_id, shape="class", geometry="{}"))
    else:
        if body.class_id is not None:
            raise HTTPException(422, "This task draws shapes, so no whole-image label applies")
        for shape in body.shapes:
            if shape.label_id not in label_ids:
                raise HTTPException(422, "That label does not belong to this project")
            rows.append(Annotation(
                project_id=project.id, item_id=item.id, annotator_id=actor.id, label_id=shape.label_id,
                shape=TASKS[task]["shape"], geometry=json.dumps(_clean_shape(task, shape.geometry)),
            ))

    db.execute(delete(Annotation).where(
        Annotation.project_id == project.id,
        Annotation.item_id == item.id,
        Annotation.annotator_id == actor.id,
    ))
    db.add_all(rows)
    record(db, actor, "annotation.save", "data_item", item.id, {"task": task, "shapes": len(rows)})
    db.commit()
    return {"item_id": item.id, "saved": len(rows)}
