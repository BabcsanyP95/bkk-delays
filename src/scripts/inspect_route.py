import argparse
import csv
import io
import sqlite3
import zipfile
from pathlib import Path

import requests
from google.transit import gtfs_realtime_pb2

from src.config import DEFAULT_DB_PATH, DEFAULT_ZIP_PATH, load_config

TRIP_UPDATES_URL = "https://go.bkk.hu/api/query/v1/ws/gtfs-rt/full/TripUpdates.pb"


def load_trip_meta(zip_path: Path, target_route_ids: set[str]) -> dict[str, tuple[str, str]]:
    meta: dict[str, tuple[str, str]] = {}
    with zipfile.ZipFile(zip_path) as zf:
        with zf.open("trips.txt") as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"))
            for row in reader:
                if row.get("route_id") in target_route_ids:
                    trip_id = (row.get("trip_id") or "").strip()
                    headsign = (row.get("trip_headsign") or "").strip()
                    direction = (row.get("direction_id") or "").strip()
                    meta[trip_id] = (headsign, direction)
    return meta


def resolve_route_ids(zip_path: Path, query: str) -> set[str]:
    matched: set[str] = {query}
    if not zip_path.exists():
        return matched
    with zipfile.ZipFile(zip_path) as zf:
        with zf.open("routes.txt") as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"))
            for row in reader:
                rid = (row.get("route_id") or "").strip()
                short = (row.get("route_short_name") or "").strip()
                if rid == query or short == query:
                    matched.add(rid)
    return matched


def fetch_license_plates(target_trip_ids: set[str], zip_path: Path) -> dict[str, str]:
    if not target_trip_ids:
        return {}
    try:
        cfg = load_config(zip_path=zip_path)
        resp = requests.get(
            TRIP_UPDATES_URL,
            params={"key": cfg.api_key},
            timeout=15,
        )
        resp.raise_for_status()
        feed = gtfs_realtime_pb2.FeedMessage()
        feed.ParseFromString(resp.content)
    except Exception as exc:
        print(f"Figyelmeztetés: rendszámok nem tölthetők be a feedből ({exc}).")
        return {}

    plates: dict[str, str] = {}
    for entity in feed.entity:
        if not entity.HasField("trip_update"):
            continue
        tu = entity.trip_update
        trip_id = tu.trip.trip_id
        if trip_id not in target_trip_ids:
            continue
        plate = (tu.vehicle.license_plate or "").strip()
        if plate:
            plates[trip_id] = plate
    return plates


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect trips for a route in a snapshot.")
    parser.add_argument("route_id", help="route_id or route_short_name (e.g. 1740 or 174).")
    parser.add_argument("--ts", type=int, default=None, help="Snapshot observed_at_utc (default: latest).")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--zip", dest="zip_path", type=Path, default=DEFAULT_ZIP_PATH)
    parser.add_argument("--no-live", action="store_true", help="Skip TripUpdates.pb lookup for license plates.")
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    try:
        ts = args.ts
        if ts is None:
            row = conn.execute("SELECT MAX(observed_at_utc) FROM delay_snapshots").fetchone()
            ts = row[0] if row else None
        if ts is None:
            print("Nincs adat a delay_snapshots táblában.")
            return

        route_ids = sorted(resolve_route_ids(args.zip_path, args.route_id))
        placeholders = ",".join("?" for _ in route_ids)
        rows = conn.execute(
            f"""
            SELECT trip_id, route_id, delay_sec
            FROM delay_snapshots
            WHERE observed_at_utc = ? AND route_id IN ({placeholders})
            ORDER BY delay_sec DESC
            """,
            (ts, *route_ids),
        ).fetchall()
    finally:
        conn.close()

    print(f"observed_at_utc={ts} | route_id={args.route_id} | trips={len(rows)}")
    if not rows:
        return

    meta = load_trip_meta(args.zip_path, set(route_ids)) if args.zip_path.exists() else {}
    trip_ids = {trip_id for trip_id, _, _ in rows}
    plates = {} if args.no_live else fetch_license_plates(trip_ids, args.zip_path)

    for trip_id, route_id, delay_sec in rows:
        headsign, direction = meta.get(trip_id, ("?", "?"))
        plate = plates.get(trip_id, "-")
        print(
            f"  {delay_sec:6d}s  plate={plate:<8s}  dir={direction}  "
            f"headsign={headsign!r}  trip_id={trip_id}  route_id={route_id}"
        )


if __name__ == "__main__":
    main()