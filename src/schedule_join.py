import csv
import io
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BUDAPEST_TZ = ZoneInfo("Europe/Budapest")


@dataclass(frozen=True)
class PlannedStopTime:
    arrival_hms: str | None
    departure_hms: str | None


def gtfs_hms_to_seconds(hms: str) -> int:
    hours, minutes, seconds = map(int, hms.strip().split(":"))
    return hours * 3600 + minutes * 60 + seconds


def gtfs_time_to_epoch(start_date: str, hms: str) -> int | None:
    try:
        hours, minutes, seconds = map(int, hms.strip().split(":"))
        midnight = datetime.strptime(start_date.strip(), "%Y%m%d").replace(tzinfo=BUDAPEST_TZ)
    except ValueError:
        return None
    planned_dt = midnight + timedelta(hours=hours, minutes=minutes, seconds=seconds)
    return int(planned_dt.timestamp())


def load_planned_stop_times(
    zip_path: Path,
    needed_trip_ids: set[str],
) -> tuple[dict[tuple[str, int], PlannedStopTime], dict[tuple[str, str], PlannedStopTime]]:
    by_seq: dict[tuple[str, int], PlannedStopTime] = {}
    by_stop: dict[tuple[str, str], PlannedStopTime] = {}

    if not needed_trip_ids or not zip_path.exists():
        return by_seq, by_stop

    with zipfile.ZipFile(zip_path) as zf:
        with zf.open("stop_times.txt") as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
            for row in reader:
                trip_id = (row.get("trip_id") or "").strip()
                if trip_id not in needed_trip_ids:
                    continue

                arr_hms = row.get("arrival_time") or None
                dep_hms = row.get("departure_time") or None
                entry = PlannedStopTime(arrival_hms=arr_hms, departure_hms=dep_hms)

                seq_raw = (row.get("stop_sequence") or "").strip()
                if seq_raw.isdigit():
                    by_seq[(trip_id, int(seq_raw))] = entry

                stop_id = (row.get("stop_id") or "").strip()
                if stop_id:
                    by_stop[(trip_id, stop_id)] = entry

    return by_seq, by_stop


def load_trip_first_departures(
    zip_path: Path,
    needed_trip_ids: set[str],
) -> dict[str, int]:
    """Visszaadja a trip_id -> legkorábbi tervezett indulás (másodperc a nap kezdetétől) térképet."""
    first_sec: dict[str, int] = {}
    if not needed_trip_ids or not zip_path.exists():
        return first_sec

    with zipfile.ZipFile(zip_path) as zf:
        with zf.open("stop_times.txt") as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
            for row in reader:
                trip_id = (row.get("trip_id") or "").strip()
                if trip_id not in needed_trip_ids:
                    continue

                hms = (row.get("departure_time") or row.get("arrival_time") or "").strip()
                if not hms:
                    continue

                try:
                    sec = gtfs_hms_to_seconds(hms)
                except ValueError:
                    continue

                prev = first_sec.get(trip_id)
                if prev is None or sec < prev:
                    first_sec[trip_id] = sec

    return first_sec


def compute_stop_delay_sec(
    start_date: str,
    stop_sequence: int,
    stop_id: str,
    arrival_time: int | None,
    departure_time: int | None,
    by_seq: dict[tuple[str, int], PlannedStopTime],
    by_stop: dict[tuple[str, str], PlannedStopTime],
    trip_id: str,
) -> int | None:
    if not start_date:
        return None

    planned = by_seq.get((trip_id, stop_sequence))
    if planned is None and stop_id:
        planned = by_stop.get((trip_id, stop_id))
    if planned is None:
        return None

    if departure_time is not None and planned.departure_hms:
        return int(departure_time) - gtfs_time_to_epoch(start_date, planned.departure_hms)
    if arrival_time is not None and planned.arrival_hms:
        return int(arrival_time) - gtfs_time_to_epoch(start_date, planned.arrival_hms)
    return None