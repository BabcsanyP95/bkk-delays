import os
from dataclasses import dataclass
from pathlib import Path

TRIP_UPDATES_URL = "https://go.bkk.hu/api/query/v1/ws/gtfs-rt/full/TripUpdates.pb"
DEFAULT_ZIP_PATH = Path("data/budapest_gtfs.zip")
DEFAULT_DB_PATH = Path("data/tracker.sqlite")


@dataclass(frozen=True)
class Config:
    api_key: str
    zip_path: Path = DEFAULT_ZIP_PATH
    db_path: Path = DEFAULT_DB_PATH


def load_env_file(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def load_config(
    zip_path: Path = DEFAULT_ZIP_PATH,
    db_path: Path = DEFAULT_DB_PATH,
    env_path: Path = Path(".env"),
) -> Config:
    load_env_file(env_path)
    api_key = os.environ.get("BKK_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("Hiányzik a BKK_API_KEY a .env fájlból vagy a környezeti változókból.")
    return Config(api_key=api_key, zip_path=zip_path, db_path=db_path)