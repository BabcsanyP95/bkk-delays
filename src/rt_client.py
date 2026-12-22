from dataclasses import dataclass
from pathlib import Path

import requests
from google.transit import gtfs_realtime_pb2

from src.config import DEFAULT_ZIP_PATH, TRIP_UPDATES_URL
from src.gtfs_io import load_routes_and_trips
from src.schedule_join import compute_stop_delay_sec, load_planned_stop_times


@dataclass(frozen=True)
class TripDelay:
    trip_id: str
    route_id: str
    delay_sec: int


def load_trip_to_route(zip_path: Path = DEFAULT_ZIP_PATH) -> tuple[dict[str, str], dict[str, str]]:
    return load_routes_and_trips(zip_path)


def _extract_first_delay(
    tu: gtfs_realtime_pb2.TripUpdate,
    by_seq,
    by_stop,
) -> int | None:
    trip_id = tu.trip.trip_id
    start_date = tu.trip.start_date

    for stu in tu.stop_time_update:
        if stu.HasField("arrival") and stu.arrival.HasField("delay"):
            return int(stu.arrival.delay)
        if stu.HasField("departure") and stu.departure.HasField("delay"):
            return int(stu.departure.delay)

        arr_time = stu.arrival.time if (stu.HasField("arrival") and stu.arrival.time) else None
        dep_time = stu.departure.time if (stu.HasField("departure") and stu.departure.time) else None

        delay = compute_stop_delay_sec(
            start_date=start_date,
            stop_sequence=int(stu.stop_sequence or 0),
            stop_id=stu.stop_id,
            arrival_time=arr_time,
            departure_time=dep_time,
            by_seq=by_seq,
            by_stop=by_stop,
            trip_id=trip_id,
        )
        if delay is not None:
            return delay

    return None


def fetch_trip_delays(
    api_key: str,
    trip_to_route: dict[str, str],
    zip_path: Path = DEFAULT_ZIP_PATH,
    timeout: float = 15.0,
) -> tuple[int, list[TripDelay]]:
    resp = requests.get(TRIP_UPDATES_URL, params={"key": api_key}, timeout=timeout)
    resp.raise_for_status()

    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(resp.content)
    feed_ts = int(feed.header.timestamp or 0)

    needed_trip_ids: set[str] = set()
    for entity in feed.entity:
        if not entity.HasField("trip_update"):
            continue
        tu = entity.trip_update
        if tu.trip.schedule_relationship == gtfs_realtime_pb2.TripDescriptor.CANCELED:
            continue
        if tu.trip.trip_id:
            needed_trip_ids.add(tu.trip.trip_id)

    by_seq, by_stop = load_planned_stop_times(zip_path, needed_trip_ids)

    delays: list[TripDelay] = []
    for entity in feed.entity:
        if not entity.HasField("trip_update"):
            continue
        tu = entity.trip_update
        if tu.trip.schedule_relationship == gtfs_realtime_pb2.TripDescriptor.CANCELED:
            continue

        trip_id = tu.trip.trip_id
        route_id = tu.trip.route_id or trip_to_route.get(trip_id)
        if not route_id:
            continue

        delay = _extract_first_delay(tu, by_seq, by_stop)
        if delay is not None:
            delays.append(TripDelay(trip_id=trip_id, route_id=route_id, delay_sec=delay))

    return feed_ts, delays