import os
from pathlib import Path

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import create_engine, pool

from apps.api.app.persistence.models import Base


config = context.config
target_metadata = Base.metadata
load_dotenv()
mode = os.getenv("GARMIN_MODE", "demo").lower()
default_name = "garmin_real.db" if mode == "real" else "garmin_demo.db"
url = os.getenv("DATABASE_URL") or f"sqlite:///./data/{default_name}"
if url.startswith("sqlite:///") and ":memory:" not in url:
    Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)


def run_migrations_offline():
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
