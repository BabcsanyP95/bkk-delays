import argparse
import time
from collections import defaultdict

from src.config import DEFAULT_DB_PATH, DEFAULT_ZIP_PATH, load_config
from src.db import connect_db, insert_snapshots
from src.rt_client import TripDelay, fetch_trip_delays, load_trip_to_route


def print_top_routes(delays: list[TripDelay], routes: dict[str, str], limit: int = 10) -> None:
    delays_by_route: dict[str, list[int]] = defaultdict(list)
    for item in delays:
        delays_by_route[item.route_id].append(item.delay_sec)

    ranked = sorted(
        (
            (rid, sum(vals) / len(vals), len(vals))
            for rid, vals in delays_by_route.items()
            if len(vals) >= 3
        ),
        key=lambda x: x[1],
        reverse=True,
    )
    for rid, avg_delay, count in ranked[:limit]:
        label = routes.get(rid, rid)
        print(f"{label:>6}  avg={avg_delay:6.1f}s  n={count}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch BKK GTFS-RT delays and store snapshots.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and print top delays without writing to SQLite.",
    )
    parser.add_argument(
        "--print",
        dest="print_top",
        action="store_true",
        help="Print top delayed routes after storing the snapshot.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    cfg = load_config(zip_path=DEFAULT_ZIP_PATH, db_path=DEFAULT_DB_PATH)

    trip_to_route, routes = load_trip_to_route(cfg.zip_path)
    feed_ts, delays = fetch_trip_delays(cfg.api_key, trip_to_route, zip_path=cfg.zip_path)
    ts = feed_ts or int(time.time())

    if args.dry_run:
        print(f"Dry-run ts={ts} | fetched={len(delays)}")
        print_top_routes(delays, routes)
        return

    rows = [(ts, d.trip_id, d.route_id, d.delay_sec) for d in delays]
    conn = connect_db(cfg.db_path)
    try:
        inserted = insert_snapshots(conn, rows)
    finally:
        conn.close()

    print(f"Snapshot ts={ts} | fetched={len(rows)} | inserted={inserted}")
    if args.print_top:
        print_top_routes(delays, routes)


if __name__ == "__main__":
    main()