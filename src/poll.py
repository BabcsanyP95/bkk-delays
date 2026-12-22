import argparse
import time

import requests

from src.config import DEFAULT_DB_PATH, DEFAULT_ZIP_PATH, load_config
from src.db import build_snapshot_rows, connect_db, insert_snapshots
from src.progress import StepLogger
from src.rt_client import fetch_trip_delays, load_trip_to_route


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Poll BKK GTFS-RT delays into SQLite.")
    parser.add_argument("--interval", type=float, default=60.0, help="Target sleep interval in seconds (default: 60).")
    parser.add_argument("--max-runs", type=int, default=None, help="Stop after N poll iterations.")
    parser.add_argument("--backoff", type=float, default=15.0, help="Wait time after transient error (default: 15).")
    parser.add_argument("--quiet", action="store_true", help="Suppress step-by-step progress output.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    progress = StepLogger(enabled=not args.quiet)

    cfg = load_config(zip_path=DEFAULT_ZIP_PATH, db_path=DEFAULT_DB_PATH)

    progress.step("Loading static GTFS trips/routes...")
    trip_to_route, _routes = load_trip_to_route(cfg.zip_path)

    conn = connect_db(cfg.db_path)
    last_feed_ts: int | None = None
    runs_done = 0
    total_inserted = 0

    try:
        while args.max_runs is None or runs_done < args.max_runs:
            loop_start = time.monotonic()
            runs_done += 1

            progress.step(f"[{runs_done}] Fetching TripUpdates.pb and joining...")
            try:
                feed_ts, delays = fetch_trip_delays(cfg.api_key, trip_to_route, zip_path=cfg.zip_path)
            except requests.RequestException as exc:
                print(f"Network error in run {runs_done}: {exc}", flush=True)
                sleep_for = args.backoff
            else:
                ts = feed_ts or int(time.time())
                if feed_ts and feed_ts == last_feed_ts:
                    print(f"Poll #{runs_done} ts={ts} | skipped (unchanged feed_ts)", flush=True)
                else:
                    rows = build_snapshot_rows(ts, delays)
                    inserted = insert_snapshots(conn, rows)
                    total_inserted += inserted
                    if feed_ts:
                        last_feed_ts = feed_ts
                    print(f"Poll #{runs_done} ts={ts} | fetched={len(rows)} | inserted={inserted}", flush=True)

                elapsed = time.monotonic() - loop_start
                sleep_for = max(0.0, args.interval - elapsed)

            if args.max_runs is not None and runs_done >= args.max_runs:
                break
            if sleep_for > 0:
                time.sleep(sleep_for)
    except KeyboardInterrupt:
        print("\nStopping on request (Ctrl+C)...", flush=True)
    finally:
        conn.close()
        progress.done(f"Poll finished: {runs_done} runs, {total_inserted} new rows total")


if __name__ == "__main__":
    main()