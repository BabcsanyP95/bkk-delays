import csv
import io
import zipfile
from pathlib import Path


def read_zip_table(zip_path: Path, filename: str) -> list[dict[str, str]]:
    if not zip_path.exists():
        return []
    with zipfile.ZipFile(zip_path) as zf:
        if filename not in zf.namelist():
            return []
        with zf.open(filename) as raw:
            return list(csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")))


def load_routes_and_trips(zip_path: Path) -> tuple[dict[str, str], dict[str, str]]:
    routes = {
        (r.get("route_id") or "").strip(): (r.get("route_short_name") or r.get("route_id") or "").strip()
        for r in read_zip_table(zip_path, "routes.txt")
        if (r.get("route_id") or "").strip()
    }
    trip_to_route = {
        (t.get("trip_id") or "").strip(): (t.get("route_id") or "").strip()
        for t in read_zip_table(zip_path, "trips.txt")
        if (t.get("trip_id") or "").strip() and (t.get("route_id") or "").strip()
    }
    return trip_to_route, routes