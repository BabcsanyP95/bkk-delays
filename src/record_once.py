import os
import time
from pathlib import Path

from src.check_rt import ZIP_PATH, fetch_trip_delays, load_env_file, load_trip_to_route
from src.db import connect_db, insert_snapshots

DB_PATH = Path("data/tracker.sqlite")


def main() -> None:
    load_env_file()
    api_key = os.environ.get("BKK_API_KEY")
    if not api_key:
        raise SystemExit("Hiányzik a BKK_API_KEY.")

    trip_to_route, _ = load_trip_to_route(ZIP_PATH)
    feed_ts, delays = fetch_trip_delays(api_key, trip_to_route)
    ts = feed_ts or int(time.time())

    rows = [(ts, d.trip_id, d.route_id, d.delay_sec) for d in delays]
    conn = connect_db(DB_PATH)
    try:
        inserted = insert_snapshots(conn, rows)
    finally:
        conn.close()

    print(f"Snapshot ts={ts} | fetched={len(rows)} | inserted={inserted}")


if __name__ == "__main__":
    main()