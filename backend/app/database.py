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


OWNER_TABLES = (
    "cats",
    "cameras",
    "devices",
    "sensor_nodes",
    "sensor_readings",
    "events",
    "activity_records",
    "recordings",
    "alerts",
    "control_commands",
    "auto_rules",
    "roi_configs",
)


def _ensure_device_columns() -> None:
    columns = {column["name"] for column in inspect(engine).get_columns("devices")}
    if "last_seen_ts_ms" not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE devices ADD COLUMN last_seen_ts_ms INTEGER"))


def _ensure_owner_columns() -> None:
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table in OWNER_TABLES:
            if table not in existing_tables:
                continue
            columns = {column["name"] for column in inspector.get_columns(table)}
            if "owner_id" not in columns:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN owner_id INTEGER"))
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_owner_id ON {table} (owner_id)"))


def init_db() -> None:
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    for sub in ("recordings", "clips", "snapshots", "reference_images"):
        (settings.storage_dir / sub).mkdir(parents=True, exist_ok=True)
    from . import models  # noqa: F401  # ensure models are registered before create_all

    Base.metadata.create_all(bind=engine)
    _ensure_device_columns()
    _ensure_owner_columns()
