import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Cat
from ..schemas import CatCreate, CatOut

router = APIRouter(prefix="/api/cats", tags=["cats"])


@router.get("", response_model=list[CatOut])
def list_cats(db: Session = Depends(get_db)):
    return db.query(Cat).order_by(Cat.id).all()


@router.post("", response_model=CatOut, status_code=201)
def create_cat(payload: CatCreate, db: Session = Depends(get_db)):
    cat = Cat(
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
def get_cat(cat_id: int, db: Session = Depends(get_db)):
    cat = db.get(Cat, cat_id)
    if not cat:
        raise HTTPException(status_code=404, detail="cat not found")
    return cat
