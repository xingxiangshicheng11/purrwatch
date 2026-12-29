import re
import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import User
from ..schemas import (
    AuthLogin,
    AuthRegister,
    PasswordChange,
    PasswordChangeOut,
    TokenOut,
    UserOut,
    UserProfileUpdate,
)
from ..services.auth import create_access_token, hash_password, verify_password
from ..services.settings_manager import ensure_default_settings

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _to_token_out(user: User) -> TokenOut:
    return TokenOut(
        access_token=create_access_token(user.id, token_version=int(user.token_version or 0)),
        token_type="bearer",
        user=UserOut(
            id=user.id,
            username=user.username,
            display_name=user.display_name,
            avatar_data_url=user.avatar_data_url,
            role=user.role,
            created_ts_ms=user.created_ts_ms,
        ),
    )


@router.post("/register", response_model=TokenOut, status_code=201)
def register(payload: AuthRegister, db: Session = Depends(get_db)):
    username = payload.username.strip()
    if not username:
        raise HTTPException(status_code=422, detail="username must not be empty")
    existing = db.query(User).filter(User.username == username).first()
    if existing is not None:
        raise HTTPException(status_code=409, detail="username already exists")
    now = int(time.time() * 1000)
    user = User(
        username=username,
        password_hash=hash_password(payload.password),
        role="user",
        created_ts_ms=now,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    ensure_default_settings(db, now, user_id=user.id)
    db.commit()
    return _to_token_out(user)


@router.post("/login", response_model=TokenOut)
def login(payload: AuthLogin, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == payload.username.strip()).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=401,
            detail="invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _to_token_out(user)


@router.post("/password", response_model=PasswordChangeOut)
def change_password(
    payload: PasswordChange,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="current password is incorrect")
    current_user.password_hash = hash_password(payload.new_password)
    current_user.token_version = int(current_user.token_version or 0) + 1
    db.commit()
    return PasswordChangeOut()


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    return current_user


AVATAR_DATA_URL_PATTERN = re.compile(r"^data:image/(?:jpeg|jpg|png|webp);base64,[A-Za-z0-9+/=]+$")


@router.patch("/me", response_model=UserOut)
def update_me(
    payload: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    fields = payload.model_fields_set
    if "display_name" in fields:
        if payload.display_name is None:
            current_user.display_name = None
        else:
            cleaned = payload.display_name.strip()
            if len(cleaned) < 2 or len(cleaned) > 16:
                raise HTTPException(status_code=422, detail="display_name must be 2-16 characters")
            current_user.display_name = cleaned
    if "avatar_data_url" in fields:
        avatar = payload.avatar_data_url
        if avatar is not None:
            if len(avatar) > 300_000 or not AVATAR_DATA_URL_PATTERN.match(avatar):
                raise HTTPException(status_code=422, detail="invalid avatar image")
        current_user.avatar_data_url = avatar
    db.commit()
    db.refresh(current_user)
    return current_user
