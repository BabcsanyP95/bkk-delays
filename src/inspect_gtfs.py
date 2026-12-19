import csv, io, zipfile
from pathlib import Path
ZIP_PATH = Path("data/budapest_gtfs.zip")
def read_table(zf, name):
    with zf.open(name) as raw:
        return list(csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")))
def main():
    with zipfile.ZipFile(ZIP_PATH) as zf:
        routes = read_table(zf, "routes.txt")
        trips = read_table(zf, "trips.txt")
    print(f"Routes: {len(routes)} | Trips: {len(trips)}")
if __name__ == "__main__":
    main()
