import csv
import io
import os
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import requests
from google.transit import gtfs_realtime_pb2

ZIP_PATH = Path("data/budapest_gtfs.zip")
TRIP_UPDATES_URL = "https://go.bkk.hu/api/query/v1/ws/gtfs-rt/full/TripUpdates.pb"



@dataclass(frozen=True)
class TripDelay:
    trip_id: str
    route_id: str
    delay_sec: int


def fetch_trip_delays(
    api_key: str,
    trip_to_route: dict[str, str],
    timeout: float = 15.0,
) -> tuple[int, list[TripDelay]]:
    resp = requests.get(TRIP_UPDATES_URL, params={"key": api_key}, timeout=timeout)
    resp.raise_for_status()

    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(resp.content)
    feed_ts = int(feed.header.timestamp or 0)

    delays: list[TripDelay] = []
    matched = 0
    unmatched = 0
    no_delay = 0

    for entity in feed.entity:
        if not entity.HasField("trip_update"):
            continue
        tu = entity.trip_update
        trip_id = tu.trip.trip_id
        route_id = tu.trip.route_id or trip_to_route.get(trip_id)

        if not route_id:
            unmatched += 1
            continue
        matched += 1

        last_delay = None
        for stu in tu.stop_time_update:
            if stu.HasField("arrival") and stu.arrival.delay != 0:
                last_delay = stu.arrival.delay
            elif stu.HasField("departure") and stu.departure.delay != 0:
                last_delay = stu.departure.delay
            elif stu.HasField("arrival") and stu.arrival.HasField("delay"):
                last_delay = stu.arrival.delay
            elif stu.HasField("departure") and stu.departure.HasField("delay"):
                last_delay = stu.departure.delay

        if last_delay is None:
            no_delay += 1
            continue

        delays.append(TripDelay(trip_id=trip_id, route_id=route_id, delay_sec=int(last_delay)))

    return feed_ts, delays

def read_table(zf: zipfile.ZipFile, filename: str) -> list[dict[str, str]]:
    with zf.open(filename) as raw:
        return list(csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")))


def load_trip_to_route(zip_path: Path) -> tuple[dict[str, str], dict[str, str]]:
    with zipfile.ZipFile(zip_path) as zf:
        routes = {r["route_id"]: r.get("route_short_name") or r["route_id"] for r in read_table(zf, "routes.txt")}
        trip_to_route = {t["trip_id"]: t["route_id"] for t in read_table(zf, "trips.txt")}
    return trip_to_route, routes

def load_env_file(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main() -> None:
    load_env_file()
    api_key = os.environ.get("BKK_API_KEY")
    if not api_key:
        raise SystemExit("Hiányzik a BKK_API_KEY környezeti változó.")

    trip_to_route, routes = load_trip_to_route(ZIP_PATH)
    feed_ts, delays = fetch_trip_delays(api_key, trip_to_route)

    delays_by_route: dict[str, list[int]] = defaultdict(list)
    for item in delays:
        delays_by_route[item.route_id].append(item.delay_sec)

    matched = len(delays)
    unmatched = 0


    print(f"Feed ts: {feed_ts} | Matched trips: {matched} | Unmatched: {unmatched}")
    ranked = sorted(
        ((rid, sum(vals) / len(vals), len(vals)) for rid, vals in delays_by_route.items() if len(vals) >= 3),
        key=lambda x: x[1],
        reverse=True,
    )
    for rid, avg_delay, count in ranked[:10]:
        label = routes.get(rid, rid)
        print(f"{label:>6}  avg={avg_delay:6.1f}s  n={count}")
    


if __name__ == "__main__":
    main()