import time

from app.database import SessionLocal
from app.models import User
from app.services.auth import hash_password

DEMO_USERNAME = "demo"
DEMO_PASSWORD = "demo123456"


def login_demo(client):
    response = client.post(
        "/api/auth/login",
        json={"username": DEMO_USERNAME, "password": DEMO_PASSWORD},
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def authenticate_demo(client):
    headers = login_demo(client)
    client.headers.update(headers)
    return headers


def demo_user_id() -> int:
    with SessionLocal() as db:
        user = db.query(User).filter(User.username == DEMO_USERNAME).first()
        if user is None:
            user = User(
                username=DEMO_USERNAME,
                password_hash=hash_password(DEMO_PASSWORD),
                role="user",
                created_ts_ms=int(time.time() * 1000),
            )
            db.add(user)
            db.commit()
            db.refresh(user)
        return int(user.id)
