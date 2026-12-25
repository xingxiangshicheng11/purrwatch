import mimetypes
import shutil
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..config import settings
from ..database import get_db
from ..models import Cat, User
from ..schemas import CatCreate, CatOut, CatRegisterOut, CatUpdate

router = APIRouter(prefix="/api/cats", tags=["cats"])


def _get_owned_cat(db: Session, cat_id: int, user_id: int) -> Cat:
    cat = db.get(Cat, cat_id)
    if not cat or cat.owner_id != user_id:
        raise HTTPException(status_code=404, detail="cat not found")
    return cat


@router.get("", response_model=list[CatOut])
def list_cats(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Cat).filter(Cat.owner_id == current_user.id).order_by(Cat.id).all()


@router.post("", response_model=CatOut, status_code=201)
def create_cat(
    payload: CatCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cat = Cat(
        owner_id=current_user.id,
        name=payload.name,
        breed=payload.breed,
        age=payload.age,
        weight_kg=payload.weight_kg,
        reference_images=payload.reference_images,
        created_ts_ms=int(time.time() * 1000),
    )
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return cat


@router.get("/{cat_id}", response_model=CatOut)
def get_cat(cat_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _get_owned_cat(db, cat_id, current_user.id)


@router.put("/{cat_id}", response_model=CatOut)
@router.patch("/{cat_id}", response_model=CatOut)
def update_cat(
    cat_id: int,
    payload: CatUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cat = _get_owned_cat(db, cat_id, current_user.id)
    for field in payload.model_fields_set:
        value = getattr(payload, field)
        if field == "name" and not value:
            continue
        setattr(cat, field, value)
    db.commit()
    db.refresh(cat)
    return cat


@router.delete("/{cat_id}", status_code=204)
def delete_cat(cat_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cat = _get_owned_cat(db, cat_id, current_user.id)
    db.delete(cat)
    db.commit()
    folder = settings.storage_dir / "reference_images" / str(cat_id)
    if folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
    return None


@router.post("/{cat_id}/reference-images", response_model=CatOut)
def upload_reference_images(
    cat_id: int,
    files: list[UploadFile] = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cat = _get_owned_cat(db, cat_id, current_user.id)
    target_dir = settings.storage_dir / "reference_images" / str(cat_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    saved: list[str] = []
    for upload in files:
        original_name = Path(upload.filename or "image.jpg").name
        suffix = Path(original_name).suffix.lower() or ".jpg"
        stored_name = f"{uuid.uuid4().hex}{suffix}"
        dest = target_dir / stored_name
        with dest.open("wb") as out:
            shutil.copyfileobj(upload.file, out)
        upload.file.close()
        saved.append(f"storage/reference_images/{cat_id}/{stored_name}")
    cat.reference_images = list(cat.reference_images or []) + saved
    db.commit()
    db.refresh(cat)
    return cat


@router.get("/{cat_id}/reference-images/{filename}")
def get_reference_image(
    cat_id: int,
    filename: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cat = _get_owned_cat(db, cat_id, current_user.id)
    if not filename or Path(filename).name != filename:
        raise HTTPException(status_code=404, detail="reference image not found")
    folder = (settings.storage_dir / "reference_images" / str(cat.id)).resolve()
    path = (folder / filename).resolve()
    try:
        path.relative_to(folder)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="reference image not found") from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="reference image not found")
    media_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    return FileResponse(path=path, media_type=media_type)


@router.post("/{cat_id}/register", response_model=CatRegisterOut)
def register_cat_features(
    cat_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cat = _get_owned_cat(db, cat_id, current_user.id)
    count = len(cat.reference_images or [])
    message = "individual cat recognition is not available in v1; reference images are stored only for future extension"
    return CatRegisterOut(cat_id=cat.id, status="deferred", reference_image_count=count, message=message)
