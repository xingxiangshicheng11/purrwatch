from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .database import get_db
from .models import User
from .services.auth import decode_access_token_claims


def extract_request_token(request: Request) -> str | None:
    authorization = request.headers.get("Authorization") or ""
    if authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if token:
            return token
    token = request.query_params.get("token")
    return token.strip() if token else None


def get_user_from_token(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    claims = decode_access_token_claims(token)
    if claims is None:
        return None
    user_id, token_version = claims
    user = db.get(User, user_id)
    if user is None or int(user.token_version or 0) != token_version:
        return None
    return user


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = extract_request_token(request)
    if not token:
        raise HTTPException(
            status_code=401,
            detail="not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = get_user_from_token(db, token)
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user
