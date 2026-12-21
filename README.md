# BKK Delays Tracker

Python-based real-time transit delay tracker for Budapest (BKK) that joins the GTFS-RT `TripUpdates.pb` feed with a static GTFS schedule archive (`routes.txt`, `trips.txt`, `stop_times.txt`) and stores snapshots in a local SQLite database.

## How It Works

BKK's `TripUpdates.pb` feed generally leaves the `delay` field empty and provides estimated/actual Unix epoch timestamps (`arrival.time`, `departure.time`) instead. The tracker:

1. Loads static GTFS `routes.txt` and `trips.txt` mappings.
2. Filters to active (non-`CANCELED`) trips in the feed and reads planned times from `stop_times.txt` (`Europe/Budapest` timezone, handling `24:00:00+` past-midnight hours).
3. Computes delay in seconds (`actual_epoch - planned_epoch`), or uses `delay` when present in the feed.
4. Persists snapshots idempotently into the SQLite `delay_snapshots` table.

## Project Structure

- `assets/inspect-route-100e.jpg` — example CLI output screenshot for `inspect_route.py`.
- `src/config.py` — `.env` loading, `BKK_API_KEY` validation, and default paths (`data/budapest_gtfs.zip`, `data/tracker.sqlite`).
- `src/rt_client.py` — GTFS-RT fetching, protobuf parsing, and the `TripDelay` model.
- `src/schedule_join.py` — filtered `stop_times.txt` loading from ZIP, first-departure helpers, and delay calculation.
- `src/db.py` — SQLite connection setup and idempotent snapshot inserts (`delay_snapshots`).
- `src/progress.py` — step-by-step progress and timing logger (`StepLogger`, `stderr`).
- `src/ingest.py` — single-snapshot CLI entrypoint (`--dry-run`, default save, `--print`, `--quiet`).
- `src/poll.py` — continuous polling loop (`--interval`, `--max-runs`, `--backoff`, `--quiet`, with `feed_ts` deduplication).
- `src/report.py` — read-only SQLite summary report for the latest snapshot.
- `src/scripts/inspect_gtfs.py` — manual diagnostic helper for the static GTFS archive.
- `src/scripts/inspect_route.py` — per-route snapshot inspector with live `TripUpdates.pb` license plate lookup, `--dedupe-plate`, `--exclude-not-started`, and `--no-live`.
- `tests/` — `pytest` unit tests for `schedule_join.py` and `db.py`.
- `.env.example` — environment variable template (no API key).
- `requirements.txt` — Python dependencies.
- `data/` *(not committed)* — local static GTFS archive (`budapest_gtfs.zip`) and generated SQLite database (`tracker.sqlite`).

## Prerequisites and Setup

### 1. Create and activate a virtual environment

    python -m venv .venv
    # Windows:
    .venv\Scripts\activate
    # Linux / macOS:
    source .venv/bin/activate

### 2. Install dependencies

    pip install -r requirements.txt
    # For running tests:
    pip install pytest

*(On Windows, `tzdata` is required for `ZoneInfo("Europe/Budapest")`.)*

### 3. Configure environment variables (`.env`)

Copy `.env.example` to `.env` and add your BKK OpenData API key:

    # Windows (CMD):
    copy .env.example .env
    # Linux / macOS:
    cp .env.example .env

Example `.env`:

    BKK_API_KEY=your_bkk_api_key_here

*(For security reasons, `.env` is not committed; only `.env.example` is tracked.)*

### 4. Static GTFS schedule (not committed)

Because of archive size and periodic updates, the static GTFS bundle and local database are ignored via `.gitignore`. Download the latest static GTFS archive from the BKK OpenData portal and place it at:

    data/budapest_gtfs.zip

`data/tracker.sqlite` is created automatically on the first save.

## Usage

    # Dry run without SQLite writes (fetches and prints top 10 delayed routes)
    python -m src.ingest --dry-run

    # Save a snapshot to SQLite
    python -m src.ingest

    # Save a snapshot and print the top 10 delayed routes from the same fetch
    python -m src.ingest --print

    # Quiet mode (suppress step logs)
    python -m src.ingest --quiet

    # Continuous polling in a single process (60s target interval, stop with Ctrl+C)
    python -m src.poll --interval 60

    # Bounded polling run (e.g., for testing)
    python -m src.poll --interval 15 --max-runs 3 --backoff 15

    # Summary report from SQLite (no API call)
    python -m src.report

    # Inspect a route (accepts route_id or route_short_name, e.g., 100E or 1005)
    python -m src.scripts.inspect_route 100E
    python -m src.scripts.inspect_route 100E --dedupe-plate --exclude-not-started
    python -m src.scripts.inspect_route 195 --no-live

    # Run unit tests
    python -m pytest -q

## Example Output

![Example inspect_route output for 100E](assets/inspect-route-100e.jpg)

## Notes

- `CANCELED` trips have no `stop_time_update` entries, so they do not appear in delay rankings.
- `ADDED` (extra) trips are typically absent from static `stop_times.txt`, so no scheduled baseline can be computed for them.
- `poll.py` keeps a single SQLite connection and preloaded `trips`/`routes` maps open for the lifetime of the process, amortizing Python/`requests`/`protobuf` startup overhead and `feed_ts` deduplication.

## Data Source and License

Real-time and static schedule data come from **BKK OpenData** (Centre for Budapest Transport) under **Creative Commons Attribution 4.0 International (CC BY 4.0)**. Attribution is required for derived data, reports, or published analyses.

## Data Quality and Known Limitations

`delay_snapshots` stores raw, post-hoc unfiltered per-`trip_id` delays derived from GTFS-RT `TripUpdates.pb` (`arrival.time` / `departure.time`) and static GTFS `stop_times.txt`. Keep these caveats in mind when interpreting reports:

- **Turnaround / overlapping `trip_id`s per vehicle:** A single physical vehicle (`vehicle.license_plate`) can appear under multiple `trip_id`s in one snapshot (for example, an unclosed prior leg and the next direction), so both may enter `delay_snapshots`.
- **Prediction outliers, unstarted trips, and small `n`:** `TripUpdates.pb` does not always include a dedicated `delay` field, and 20–60 minute estimation/dispatch anomalies occur even alongside otherwise on-time services. Unassigned/predicted trips without a vehicle plate often show rounded per-minute offsets or `0s`. With small `n`, `AVG(delay_sec)` can be heavily skewed.
- **Live license plate lookup in diagnostics:** `src/scripts/inspect_route.py` resolves plates from the current `TripUpdates.pb` feed by `trip_id`, so older `--ts` snapshots or inactive trips may show `-`. Use `--dedupe-plate` and `--exclude-not-started` as diagnostic filters only, keeping raw snapshots intact.
- **Recommended verification:** When investigating outlier route averages, inspect `n`, `min`/`max`, and median alongside `src/scripts/inspect_route.py` before altering `schedule_join.py` filtering.