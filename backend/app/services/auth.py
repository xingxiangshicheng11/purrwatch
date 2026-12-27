import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from ..config import settings

PBKDF2_ITERATIONS = 200_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), PBKDF2_ITERATIONS).hex()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iterations, salt, expected = stored_hash.split("$", 3)
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    try:
        iteration_count = int(iterations)
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), iteration_count).hex()
    return hmac.compare_digest(digest, expected)


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _sign(body: str) -> str:
    signature = hmac.new(settings.auth_secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    return _b64encode(signature)


def create_access_token(user_id: int, now_ms: int | None = None, token_version: int = 0) -> str:
    issued_ms = int(now_ms if now_ms is not None else time.time() * 1000)
    payload: dict[str, Any] = {
        "sub": user_id,
        "ver": int(token_version),
        "iat": issued_ms,
        "exp": issued_ms + settings.auth_token_ttl_s * 1000,
    }
    body = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    return f"{body}.{_sign(body)}"


def decode_access_token_claims(token: str, now_ms: int | None = None) -> tuple[int, int] | None:
    try:
        body, signature = token.split(".", 1)
    except ValueError:
        return None
    if not hmac.compare_digest(_sign(body), signature):
        return None
    try:
        payload = json.loads(_b64decode(body).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    now = int(now_ms if now_ms is not None else time.time() * 1000)
    exp = payload.get("exp")
    sub = payload.get("sub")
    ver = payload.get("ver", 0)
    if not isinstance(exp, int) or exp < now or not isinstance(sub, int) or not isinstance(ver, int):
        return None
    return sub, ver


def decode_access_token(token: str, now_ms: int | None = None) -> int | None:
    claims = decode_access_token_claims(token, now_ms=now_ms)
    return None if claims is None else claims[0]
