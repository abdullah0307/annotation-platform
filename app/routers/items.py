import hashlib
import re
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..config import IMAGE_EXTENSIONS, MAX_UPLOAD_BYTES, UPLOAD_DIR
from ..database import get_db
from ..deps import ProjectAccess, get_current_user, require_project_perm
from ..models import Annotation, DataItem, User
from ..permissions import DATA_UPLOAD, DATA_VIEW
from ..schemas import ItemOut, UploadResult
from ..services import ensure_writable, record

router = APIRouter(prefix="/api/projects/{project_id}/items", tags=["data"])

CHUNK = 1024 * 1024


def classify_file(filename: str) -> str | None:
    lower = filename.lower()
    if lower.endswith(".nii") or lower.endswith(".nii.gz"):
        return "nifti"
    suffix = Path(lower).suffix
    if suffix == ".dcm":
        return "dicom"
    if suffix in IMAGE_EXTENSIONS:
        return "image"
    return None


def _safe_name(filename: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename).name)[:150] or "file"


def _item_out(item: DataItem, uploader_email: str | None) -> ItemOut:
    return ItemOut(
        id=item.id,
        filename=item.filename,
        kind=item.kind,
        content_type=item.content_type,
        size_bytes=item.size_bytes,
        sha256=item.sha256,
        uploaded_at=item.uploaded_at,
        uploaded_by=uploader_email,
    )


def _project_dir(project_id: int) -> Path:
    return UPLOAD_DIR / str(project_id)


def _get_item(db: Session, project_id: int, item_id: int) -> DataItem:
    item = db.get(DataItem, item_id)
    if item is None or item.project_id != project_id:
        raise HTTPException(404, "File not found in this project")
    return item


@router.get("", response_model=list[ItemOut])
def list_items(access: ProjectAccess = Depends(require_project_perm(DATA_VIEW)), db: Session = Depends(get_db)):
    rows = db.execute(
        select(DataItem, User.email)
        .outerjoin(User, User.id == DataItem.uploaded_by_id)
        .where(DataItem.project_id == access.project.id)
        .order_by(DataItem.filename)
    ).all()
    return [_item_out(item, email) for item, email in rows]


@router.post("", response_model=UploadResult, status_code=201)
def upload_items(
    files: list[UploadFile] = File(...),
    access: ProjectAccess = Depends(require_project_perm(DATA_UPLOAD)),
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_writable(access.project)
    project_id = access.project.id
    target_dir = _project_dir(project_id)
    target_dir.mkdir(parents=True, exist_ok=True)

    existing_hashes = set(db.scalars(select(DataItem.sha256).where(DataItem.project_id == project_id)))
    uploaded: list[DataItem] = []
    skipped: list[dict] = []

    for upload in files:
        name = _safe_name(upload.filename or "")
        kind = classify_file(name)
        if kind is None:
            skipped.append({"filename": name, "reason": "Unsupported file type"})
            continue

        stored_name = f"{uuid4().hex}_{name}"
        path = target_dir / stored_name
        digest = hashlib.sha256()
        size = 0
        too_big = False
        with path.open("wb") as out:
            while chunk := upload.file.read(CHUNK):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    too_big = True
                    break
                digest.update(chunk)
                out.write(chunk)

        if too_big:
            path.unlink(missing_ok=True)
            skipped.append({"filename": name, "reason": "File is larger than the upload limit"})
            continue

        sha = digest.hexdigest()
        if sha in existing_hashes:
            path.unlink(missing_ok=True)
            skipped.append({"filename": name, "reason": "Duplicate of a file already in this project"})
            continue

        existing_hashes.add(sha)
        item = DataItem(
            project_id=project_id,
            filename=name,
            stored_name=stored_name,
            kind=kind,
            content_type=upload.content_type or "application/octet-stream",
            size_bytes=size,
            sha256=sha,
            uploaded_by_id=actor.id,
        )
        db.add(item)
        db.flush()
        uploaded.append(item)

    record(db, actor, "data.upload", "project", project_id,
           {"uploaded": [i.filename for i in uploaded], "skipped": [s["filename"] for s in skipped]})
    db.commit()
    return UploadResult(uploaded=[_item_out(i, actor.email) for i in uploaded], skipped=skipped)


@router.get("/{item_id}/file")
def download_item(
    item_id: int,
    access: ProjectAccess = Depends(require_project_perm(DATA_VIEW)),
    db: Session = Depends(get_db),
):
    item = _get_item(db, access.project.id, item_id)
    path = _project_dir(access.project.id) / item.stored_name
    if not path.exists():
        raise HTTPException(404, "The stored file is missing")
    return FileResponse(path, media_type=item.content_type, filename=item.filename)


@router.delete("/{item_id}", status_code=204)
def delete_item(
    item_id: int,
    access: ProjectAccess = Depends(require_project_perm(DATA_UPLOAD)),
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_writable(access.project)
    item = _get_item(db, access.project.id, item_id)
    (_project_dir(access.project.id) / item.stored_name).unlink(missing_ok=True)
    record(db, actor, "data.delete", "data_item", item.id, {"filename": item.filename})
    db.execute(delete(Annotation).where(Annotation.item_id == item.id))  # labels on a deleted image go with it
    db.delete(item)
    db.commit()
    return Response(status_code=204)
