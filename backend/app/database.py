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


EXTRA_COLUMNS: dict[str, dict[str, str]] = {
    "users": {"token_version": "INTEGER", "display_name": "TEXT", "avatar_data_url": "TEXT"},
    "cats": {"gender": "TEXT", "tag": "TEXT"},
    "devices": {
        "last_seen_ts_ms": "INTEGER",
        "room": "TEXT",
        "brand": "TEXT",
        "model": "TEXT",
        "manual_override_ts_ms": "INTEGER",
    },
    "cameras": {"last_seen_ts_ms": "INTEGER"},
    "sensor_nodes": {"name": "TEXT", "location": "TEXT"},
    "sensor_readings": {
        "illuminance": "REAL",
        "pir_motion": "INTEGER",
        "smoke_mv": "REAL",
        "smoke_alarm": "INTEGER",
    },
}


def _ensure_extra_columns() -> None:
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, expected in EXTRA_COLUMNS.items():
            if table not in existing_tables:
                continue
            columns = {column["name"] for column in inspector.get_columns(table)}
            for name, sql_type in expected.items():
                if name not in columns:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}"))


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
    _ensure_extra_columns()
    _ensure_owner_columns()
