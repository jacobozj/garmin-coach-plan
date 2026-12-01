"""Run migrations after runtime volumes mount, then start the API."""

import os
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config
from dotenv import load_dotenv


def main():
    load_dotenv()
    default_name = "garmin_real.db" if os.getenv("GARMIN_MODE", "demo").lower() == "real" else "garmin_demo.db"
    url = os.getenv("DATABASE_URL") or f"sqlite:///./data/{default_name}"
    os.environ["DATABASE_URL"] = url
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(Config("alembic.ini"), "head")
    uvicorn.run("apps.api.app.main:app", host="127.0.0.1", port=int(os.getenv("PORT", "8000")))


if __name__ == "__main__":
    main()
