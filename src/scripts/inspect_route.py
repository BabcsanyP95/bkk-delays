import argparse
import csv
import io
import sqlite3
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import requests
from google.transit import gtfs_realtime_pb2

from src.config import DEFAULT_DB_PATH, DEFAULT_ZIP_PATH, load_config
from src.schedule_join import BUDAPEST_TZ, load_trip_first_departures

TRIP_UPDATES_URL = "https://go.bkk.hu/api/query/v1/ws/gtfs-rt/full/TripUpdates.pb"


@dataclass(frozen=True)
class LiveTripMeta:
    plate: str
    updated_at: int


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


def fetch_live_trip_meta(target_trip_ids: set[str], zip_path: Path) -> dict[str, LiveTripMeta]:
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
        print(f"Figyelmeztetés: élő feed nem tölthető be ({exc}).")
        return {}

    result: dict[str, LiveTripMeta] = {}
    for entity in feed.entity:
        if not entity.HasField("trip_update"):
            continue
        tu = entity.trip_update
        trip_id = tu.trip.trip_id
        if trip_id not in target_trip_ids:
            continue

        plate = (tu.vehicle.license_plate or "").strip()
        if not plate:
            continue

        ts = int(tu.timestamp or 0)
        if ts == 0:
            for stu in tu.stop_time_update:
                arr = int(stu.arrival.time or 0)
                dep = int(stu.departure.time or 0)
                ts = max(ts, arr, dep)

        prev = result.get(trip_id)
        if prev is None or ts >= prev.updated_at:
            result[trip_id] = LiveTripMeta(plate=plate, updated_at=ts)

    return result


def dedupe_by_latest_plate(
    rows: list[tuple[str, str, int]],
    live_meta: dict[str, LiveTripMeta],
) -> tuple[list[tuple[str, str, int]], int]:
    best_idx_by_plate: dict[str, tuple[int, LiveTripMeta]] = {}
    dropped_indices: set[int] = set()

    for idx, (trip_id, _, _) in enumerate(rows):
        meta = live_meta.get(trip_id)
        if not meta or not meta.plate:
            continue

        existing = best_idx_by_plate.get(meta.plate)
        if existing is None:
            best_idx_by_plate[meta.plate] = (idx, meta)
            continue

        prev_idx, prev_meta = existing
        if meta.updated_at >= prev_meta.updated_at:
            dropped_indices.add(prev_idx)
            best_idx_by_plate[meta.plate] = (idx, meta)
        else:
            dropped_indices.add(idx)

    filtered = [row for idx, row in enumerate(rows) if idx not in dropped_indices]
    return filtered, len(dropped_indices)


def is_not_started(trip_id: str, observed_at_utc: int, first_sec_by_trip: dict[str, int]) -> bool:
    first_sec = first_sec_by_trip.get(trip_id)
    if first_sec is None:
        return False

    obs_dt = datetime.fromtimestamp(observed_at_utc, BUDAPEST_TZ)
    midnight = obs_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    planned_epoch = int((midnight + timedelta(seconds=first_sec)).timestamp())

    # Éjfél körüli meneteknél (pl. 00:10-kor megfigyelt, előző napi 24:xx-es járat) ne dobjuk ki tévesen.
    if planned_epoch - observed_at_utc > 12 * 3600:
        prev_midnight = midnight - timedelta(days=1)
        planned_epoch = int((prev_midnight + timedelta(seconds=first_sec)).timestamp())

    return planned_epoch > observed_at_utc


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect trips for a route in a snapshot.")
    parser.add_argument("route_id", help="route_id or route_short_name (e.g. 1740 or 174).")
    parser.add_argument("--ts", type=int, default=None, help="Snapshot observed_at_utc (default: latest).")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--zip", dest="zip_path", type=Path, default=DEFAULT_ZIP_PATH)
    parser.add_argument("--no-live", action="store_true", help="Skip TripUpdates.pb lookup for license plates.")
    parser.add_argument(
        "--dedupe-plate",
        action="store_true",
        help="Keep only the most recent trip per license plate using live TripUpdates.pb timestamps.",
    )
    parser.add_argument(
        "--exclude-not-started",
        action="store_true",
        help="Exclude trips whose scheduled first departure is after observed_at_utc.",
    )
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

    if not rows:
        print(f"observed_at_utc={ts} | route_id={args.route_id} | trips=0")
        return

    meta = load_trip_meta(args.zip_path, set(route_ids)) if args.zip_path.exists() else {}
    trip_ids = {trip_id for trip_id, _, _ in rows}

    not_started_count = 0
    working_rows = rows
    if args.exclude_not_started and args.zip_path.exists():
        first_sec_by_trip = load_trip_first_departures(args.zip_path, trip_ids)
        working_rows = []
        for row in rows:
            if is_not_started(row[0], ts, first_sec_by_trip):
                not_started_count += 1
            else:
                working_rows.append(row)

    working_trip_ids = {trip_id for trip_id, _, _ in working_rows}
    live_meta = {} if args.no_live else fetch_live_trip_meta(working_trip_ids, args.zip_path)

    deduped_count = 0
    display_rows = working_rows
    if args.dedupe_plate and live_meta:
        display_rows, deduped_count = dedupe_by_latest_plate(working_rows, live_meta)

    extra_parts: list[str] = []
    if args.exclude_not_started:
        extra_parts.append(f"excluded_not_started={not_started_count}")
    if args.dedupe_plate:
        extra_parts.append(f"deduped_plates={deduped_count}")
    suffix = f" ({', '.join(extra_parts)})" if extra_parts else ""

    print(f"observed_at_utc={ts} | route_id={args.route_id} | trips={len(display_rows)}{suffix}")

    for trip_id, route_id, delay_sec in display_rows:
        headsign, direction = meta.get(trip_id, ("?", "?"))
        live = live_meta.get(trip_id)
        plate = live.plate if live else "-"
        print(
            f"  {delay_sec:6d}s  plate={plate:<8s}  dir={direction}  "
            f"headsign={headsign!r}  trip_id={trip_id}  route_id={route_id}"
        )


if __name__ == "__main__":
    main()