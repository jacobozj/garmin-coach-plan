import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker


def make_session_factory(url: str | None = None) -> sessionmaker[Session]:
    mode = os.getenv("GARMIN_MODE", "demo").lower()
    default_name = "garmin_real.db" if mode == "real" else "garmin_demo.db"
    url = url or os.getenv("DATABASE_URL") or f"sqlite:///./data/{default_name}"
    if url.startswith("sqlite:///") and ":memory:" not in url:
        raw_path = url.removeprefix("sqlite:///")
        Path(raw_path).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args={"check_same_thread": False} if url.startswith("sqlite:") else {})
    return sessionmaker(bind=engine, expire_on_commit=False)
