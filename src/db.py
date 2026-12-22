import sqlite3
from pathlib import Path
from typing import Iterable, Protocol

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS delay_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    observed_at_utc INTEGER NOT NULL,
    trip_id TEXT NOT NULL,
    route_id TEXT,
    delay_sec INTEGER NOT NULL,
    UNIQUE(observed_at_utc, trip_id)
);

CREATE INDEX IF NOT EXISTS idx_snapshots_route_time
    ON delay_snapshots(route_id, observed_at_utc);
"""


class HasDelayRow(Protocol):
    trip_id: str
    route_id: str | None
    delay_sec: int


def connect_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA_SQL)
    return conn


def build_snapshot_rows(
    observed_at_utc: int,
    delays: Iterable[HasDelayRow],
) -> list[tuple[int, str, str | None, int]]:
    return [(observed_at_utc, d.trip_id, d.route_id, d.delay_sec) for d in delays]


def insert_snapshots(
    conn: sqlite3.Connection,
    rows: list[tuple[int, str, str | None, int]],
) -> int:
    before = conn.total_changes
    with conn:
        conn.executemany(
            """
            INSERT OR IGNORE INTO delay_snapshots
                (observed_at_utc, trip_id, route_id, delay_sec)
            VALUES (?, ?, ?, ?)
            """,
            rows,
        )
    return conn.total_changes - before