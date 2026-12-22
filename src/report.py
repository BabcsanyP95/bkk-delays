import sqlite3
from pathlib import Path

from src.config import DEFAULT_DB_PATH, DEFAULT_ZIP_PATH
from src.rt_client import load_trip_to_route


def main(db_path: Path = DEFAULT_DB_PATH) -> None:
    if not db_path.exists():
        raise SystemExit(f"Missing {db_path} — run `python -m src.ingest` first.")

    _, routes = load_trip_to_route(DEFAULT_ZIP_PATH)

    conn = sqlite3.connect(db_path)
    try:
        total_rows, snapshots, latest_ts = conn.execute(
            """
            SELECT COUNT(*), COUNT(DISTINCT observed_at_utc), MAX(observed_at_utc)
            FROM delay_snapshots
            """
        ).fetchone()

        if not latest_ts:
            print("Database is empty.")
            return

        rows = conn.execute(
            """
            SELECT route_id, AVG(delay_sec) AS avg_delay, COUNT(*) AS n
            FROM delay_snapshots
            WHERE observed_at_utc = ? AND route_id IS NOT NULL
            GROUP BY route_id
            HAVING COUNT(*) >= 3
            ORDER BY avg_delay DESC
            LIMIT 10
            """,
            (latest_ts,),
        ).fetchall()
    finally:
        conn.close()

    print(f"DB rows: {total_rows} | Snapshots: {snapshots} | Latest ts: {latest_ts}")
    for rid, avg_delay, n in rows:
        label = routes.get(rid, rid)
        print(f"{label:>6}  avg={avg_delay:6.1f}s  n={n}")


if __name__ == "__main__":
    main()