import io
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from src.schedule_join import (
    BUDAPEST_TZ,
    PlannedStopTime,
    compute_stop_delay_sec,
    gtfs_time_to_epoch,
    load_planned_stop_times,
)


def _make_gtfs_zip(zip_path: Path, stop_times_csv: str) -> None:
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("stop_times.txt", stop_times_csv)


def test_gtfs_time_to_epoch_handles_24h_plus() -> None:
    base_epoch = gtfs_time_to_epoch("20261221", "00:00:00")
    after_midnight_epoch = gtfs_time_to_epoch("20261221", "24:15:30")

    assert after_midnight_epoch - base_epoch == 24 * 3600 + 15 * 60 + 30
    dt = datetime.fromtimestamp(after_midnight_epoch, ZoneInfo("Europe/Budapest"))
    assert dt.strftime("%Y-%m-%d %H:%M:%S") == "2026-12-22 00:15:30"


def test_load_planned_stop_times_filters_trips_and_handles_bom(tmp_path: Path) -> None:
    zip_path = tmp_path / "gtfs.zip"
    csv_content = (
        "\ufefftrip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
        "T1,07:50:00,07:50:30,S1,1\n"
        "T1,07:55:00,07:55:00,S2,2\n"
        "T2,08:00:00,08:00:00,S1,1\n"
    )
    _make_gtfs_zip(zip_path, csv_content)

    by_seq, by_stop = load_planned_stop_times(zip_path, {"T1"})

    assert set(by_seq.keys()) == {("T1", 1), ("T1", 2)}
    assert by_seq[("T1", 1)] == PlannedStopTime("07:50:00", "07:50:30")
    assert by_stop[("T1", "S2")] == PlannedStopTime("07:55:00", "07:55:00")
    assert ("T2", 1) not in by_seq


def test_load_planned_stop_times_empty_trips_returns_empty(tmp_path: Path) -> None:
    zip_path = tmp_path / "gtfs.zip"
    _make_gtfs_zip(zip_path, "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n")

    by_seq, by_stop = load_planned_stop_times(zip_path, set())
    assert by_seq == {}
    assert by_stop == {}


def test_compute_stop_delay_prefers_departure_then_falls_back_to_arrival() -> None:
    planned_dep = gtfs_time_to_epoch("20261221", "08:00:00")
    planned_arr = gtfs_time_to_epoch("20261221", "07:58:00")
    by_seq = {("T1", 1): PlannedStopTime("07:58:00", "08:00:00")}

    # Ha mindkettő megvan, departure alapján számol
    delay_dep = compute_stop_delay_sec(
        start_date="20261221",
        stop_sequence=1,
        stop_id="S1",
        arrival_time=planned_arr + 60,
        departure_time=planned_dep + 180,
        by_seq=by_seq,
        by_stop={},
        trip_id="T1",
    )
    assert delay_dep == 180

    # Ha departure hiányzik, arrival alapján számol
    delay_arr = compute_stop_delay_sec(
        start_date="20261221",
        stop_sequence=1,
        stop_id="S1",
        arrival_time=planned_arr - 30,
        departure_time=None,
        by_seq=by_seq,
        by_stop={},
        trip_id="T1",
    )
    assert delay_arr == -30


def test_compute_stop_delay_falls_back_to_stop_id_and_handles_missing() -> None:
    planned_dep = gtfs_time_to_epoch("20261221", "08:00:00")
    by_stop = {("T1", "S_FALLBACK"): PlannedStopTime("07:59:00", "08:00:00")}

    delay = compute_stop_delay_sec(
        start_date="20261221",
        stop_sequence=99,
        stop_id="S_FALLBACK",
        arrival_time=None,
        departure_time=planned_dep + 120,
        by_seq={},
        by_stop=by_stop,
        trip_id="T1",
    )
    assert delay == 120

    assert compute_stop_delay_sec("", 1, "S1", 100, 100, {}, {}, "T1") is None
    assert compute_stop_delay_sec("20261221", 1, "S1", None, None, by_stop, {}, "T1") is None