from pathlib import Path

from src.config import DEFAULT_ZIP_PATH
from src.gtfs_io import read_zip_table


def main(zip_path: Path = DEFAULT_ZIP_PATH) -> None:
    routes = read_zip_table(zip_path, "routes.txt")
    trips = read_zip_table(zip_path, "trips.txt")
    print(f"Routes: {len(routes)} | Trips: {len(trips)}")


if __name__ == "__main__":
    main()