from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


engine = create_engine(
    f"sqlite:///{settings.db_path.as_posix()}",
    connect_args={"check_same_thread": False},
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_device_columns() -> None:
    columns = {column["name"] for column in inspect(engine).get_columns("devices")}
    if "last_seen_ts_ms" not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE devices ADD COLUMN last_seen_ts_ms INTEGER"))


def init_db() -> None:
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    for sub in ("recordings", "clips", "snapshots", "reference_images"):
        (settings.storage_dir / sub).mkdir(parents=True, exist_ok=True)
    from . import models  # noqa: F401  # ensure models are registered before create_all

    Base.metadata.create_all(bind=engine)
    _ensure_device_columns()
